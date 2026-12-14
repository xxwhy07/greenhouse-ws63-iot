/*
 * 温室育苗 - 星闪 WS63 开发板主程序
 * AHT20 温湿度 -> OLED 显示 -> 按键控制 RGB 三色灯 -> 串口 JSON 上云桥接
 *
 * 三个功能：
 *  1) 读出来显示出来：AHT20 每 1 秒读一次并刷新 OLED，环境变化数字实时跟随
 *  2) 按一下灯就变：GPIO8 按键带消抖，每按一次核心板 SK6805 RGB 灯循环换色
 *                   灭 -> 红 -> 绿 -> 蓝 -> 灭 ...（屏幕上不再显示 ON/OFF 文字）
 *  3) 传上去看得见：每 5 秒上报华为云 IoTDA，与屏幕共用同一份数据，数值一致
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "pinctrl.h"
#include "common_def.h"
#include "soc_osal.h"
#include "gpio.h"
#include "hal_gpio.h"
#include "watchdog.h"
#include "i2c.h"
#include "osal_debug.h"
#include "osal_interrupt.h"
#include "ssd1306_fonts.h"
#include "ssd1306.h"
#include "app_init.h"
#include "aht20.h"

#define OLED_TASK_STACK_SIZE 0x1000
#define OLED_TASK_PRIO       17
#define I2C_MASTER_BUS       1
#define I2C_SCL_PIN          15
#define I2C_SDA_PIN          16
#define I2C_PIN_MODE         2
#define I2C_BANDRATE         400000
#define I2C_HS_CODE          0
#define BUTTON_PIN           8     /* OLED 板按键(SWITCH 网络)，实测引脚 */
#define DISPLAY_INTERVAL_MS  1000  /* OLED / 传感器刷新周期 */
#define REPORT_INTERVAL_MS   5000  /* 云端上报周期 */
#define POLL_INTERVAL_MS     10    /* 按键轮询周期 */
#define DEBOUNCE_SAMPLES     5     /* 消抖：连续 5 次(50ms)电平一致才算稳定 */

/* 核心板板载 SK6805-EC20 可寻址 RGB 灯（GPIO5） */
#define RGB_LED_PIN          5
#define RGB_LED_PIN_MODE     4
#define RGB_GPIO_SET_ADDR    0x44028030
#define RGB_GPIO_CLEAR_ADDR  0x44028034
#define SK6805_ONE_HIGH_DELAY 20
#define SK6805_ONE_LOW_DELAY  4
#define SK6805_ZERO_HIGH_DELAY 7
#define SK6805_ZERO_LOW_DELAY  18

/* 全局状态：屏幕与上报共用同一份最新数据，保证一致 */
static volatile int g_color_idx = 0;           /* 0=灭 1=红 2=绿 3=蓝 */
static volatile int g_oled_dirty = 1;
static char g_temp_str[16] = "--.-";
static unsigned int g_hum = 0;
static int g_sensor_ok = 0;
static aht20_data_t g_sensor;

/* 按键消抖状态机 */
static unsigned char g_btn_level = 1;
static unsigned char g_btn_raw_prev = 1;
static unsigned char g_btn_same_cnt = 0;

/* ============ SK6805 RGB 灯驱动（移植自官方 sle_rssi_ranging 例程）============ */

static inline void rgb_delay(uint8_t read_count)
{
    volatile uint32_t value;
    uint8_t i;
    for (i = 0; i < read_count; i++) {
        uapi_reg_read32(RGB_GPIO_SET_ADDR, value);
    }
    unused(value);
}

static inline void rgb_send_one(void)
{
    uapi_reg_setbit(RGB_GPIO_SET_ADDR, RGB_LED_PIN);
    rgb_delay(SK6805_ONE_HIGH_DELAY);
    uapi_reg_setbit(RGB_GPIO_CLEAR_ADDR, RGB_LED_PIN);
    rgb_delay(SK6805_ONE_LOW_DELAY);
}

static inline void rgb_send_zero(void)
{
    uapi_reg_setbit(RGB_GPIO_SET_ADDR, RGB_LED_PIN);
    rgb_delay(SK6805_ZERO_HIGH_DELAY);
    uapi_reg_setbit(RGB_GPIO_CLEAR_ADDR, RGB_LED_PIN);
    rgb_delay(SK6805_ZERO_LOW_DELAY);
}

static void rgb_send_byte(uint8_t value)
{
    uint8_t mask;
    for (mask = 0x80U; mask != 0U; mask >>= 1U) {
        if ((value & mask) != 0U) {
            rgb_send_one();
        } else {
            rgb_send_zero();
        }
    }
}

/* 发送并锁存一个 24 位 GRB 颜色（关中断保证时序不被打断） */
static void rgb_set(uint8_t red, uint8_t green, uint8_t blue)
{
    uint32_t irq_status = osal_irq_lock();
    rgb_send_byte(green);   /* SK6805 GRB 顺序 */
    rgb_send_byte(red);
    rgb_send_byte(blue);
    osal_irq_restore(irq_status);
    osal_msleep(1);         /* 复位/锁存间隔 */
}

/* 根据颜色索引设置 RGB 灯 */
static void rgb_apply(int idx)
{
    switch (idx) {
        case 1:  rgb_set(0xFF, 0x00, 0x00); break;  /* 红 */
        case 2:  rgb_set(0x00, 0xFF, 0x00); break;  /* 绿 */
        case 3:  rgb_set(0x00, 0x00, 0xFF); break;  /* 蓝 */
        default: rgb_set(0x00, 0x00, 0x00);         /* 灭 */
                 rgb_set(0x00, 0x00, 0x00); break;
    }
}

static void rgb_init(void)
{
    uapi_pin_set_mode(RGB_LED_PIN, RGB_LED_PIN_MODE);
    uapi_gpio_set_dir(RGB_LED_PIN, GPIO_DIRECTION_OUTPUT);
    uapi_reg_setbit(RGB_GPIO_CLEAR_ADDR, RGB_LED_PIN);
    osal_msleep(1);
    /* SK6805 上电可能残留颜色，发两次全黑帧清除 */
    rgb_set(0, 0, 0);
    rgb_set(0, 0, 0);
}

/* ============================================================ */

static void format_temperature(int tenths, char *buf, size_t len)
{
    int integer = tenths / 10;
    int decimal = tenths % 10;
    if (decimal < 0) {
        decimal = -decimal;
    }
    if (tenths < 0 && integer == 0) {
        snprintf(buf, len, "-0.%d", decimal);
    } else {
        snprintf(buf, len, "%d.%d", integer, decimal);
    }
}

/* 初始化按键上拉输入 */
static void button_init(void)
{
    uapi_pin_set_mode(BUTTON_PIN, HAL_PIO_FUNC_GPIO);
    gpio_select_core(BUTTON_PIN, CORES_APPS_CORE);
    uapi_pin_set_pull(BUTTON_PIN, PIN_PULL_TYPE_UP);
    uapi_gpio_set_dir(BUTTON_PIN, GPIO_DIRECTION_INPUT);
    g_btn_level = (unsigned char)uapi_gpio_get_val(BUTTON_PIN);
    g_btn_raw_prev = g_btn_level;
    g_btn_same_cnt = 0;
    osal_printk("[main] button init GPIO%d, level=%u\r\n",
                BUTTON_PIN, (unsigned int)g_btn_level);
}

/*
 * 按键消抖：原始电平连续 N 次一致才更新"稳定电平"。
 * 只有稳定电平出现高->低(下降沿)才换色，一次按下仅触发一次。
 */
static void poll_button(void)
{
    unsigned char raw = (unsigned char)uapi_gpio_get_val(BUTTON_PIN);

    if (raw == g_btn_raw_prev) {
        if (g_btn_same_cnt < DEBOUNCE_SAMPLES) {
            g_btn_same_cnt++;
        }
    } else {
        g_btn_raw_prev = raw;
        g_btn_same_cnt = 1;
        return;
    }

    if (g_btn_same_cnt >= DEBOUNCE_SAMPLES && raw != g_btn_level) {
        unsigned char old = g_btn_level;
        g_btn_level = raw;
        if (old == 1 && raw == 0) {
            /* 循环换色：0->1->2->3->0 */
            g_color_idx = (g_color_idx + 1) % 4;
            rgb_apply(g_color_idx);
            osal_printk("[button] pressed, color idx=%d\r\n", g_color_idx);
        }
    }
}

/* 重绘 OLED：只显示温湿度，不再显示 LED 的 ON/OFF 文字 */
static void oled_redraw(void)
{
    char line[32];

    ssd1306_Fill(Black);
    ssd1306_SetCursor(0, 0);
    ssd1306_DrawString("Greenhouse", Font_7x10, White);

    ssd1306_SetCursor(0, 16);
    if (g_sensor_ok) {
        snprintf(line, sizeof(line), "T:%sC  H:%u%%", g_temp_str, g_hum);
    } else {
        snprintf(line, sizeof(line), "T:--.- H:--%%");
    }
    ssd1306_DrawString(line, Font_7x10, White);

    ssd1306_SetCursor(0, 34);
    ssd1306_DrawString("WS63 + IoTDA", Font_7x10, White);

    ssd1306_UpdateScreen();
    g_oled_dirty = 0;
}

static void OledTask(void)
{
    errcode_t ret;
    int display_tick = 0;
    int report_tick = 0;

    uapi_pin_set_mode(I2C_SCL_PIN, I2C_PIN_MODE);
    uapi_pin_set_mode(I2C_SDA_PIN, I2C_PIN_MODE);
    ret = uapi_i2c_master_init(I2C_MASTER_BUS, I2C_BANDRATE, I2C_HS_CODE);
    if (ret != ERRCODE_SUCC) {
        osal_printk("[main] I2C init failed: 0x%x\r\n", ret);
    }

    button_init();
    rgb_init();

    ssd1306_Init();
    ssd1306_Fill(Black);
    ssd1306_SetCursor(0, 0);
    ssd1306_DrawString("Greenhouse", Font_7x10, White);
    ssd1306_UpdateScreen();

    ret = aht20_init();
    osal_printk("[main] AHT20 init ret=0x%x\r\n", ret);

    while (1) {
        uapi_watchdog_kick();

        /* 功能2：按键检测(消抖) + 换色 */
        poll_button();

        if (g_oled_dirty) {
            oled_redraw();
        }

        display_tick += POLL_INTERVAL_MS;
        if (display_tick >= DISPLAY_INTERVAL_MS) {
            display_tick = 0;
            /* 功能1：每 1 秒读传感器并刷新屏幕 */
            ret = aht20_read(&g_sensor);
            if (ret == ERRCODE_SUCC) {
                g_sensor_ok = 1;
                format_temperature(g_sensor.temperature_tenths, g_temp_str, sizeof(g_temp_str));
                g_hum = g_sensor.humidity_tenths / 10;
            } else {
                g_sensor_ok = 0;
                osal_printk("[main] AHT20 read failed: 0x%x\r\n", ret);
            }
            oled_redraw();
        }

        report_tick += POLL_INTERVAL_MS;
        if (report_tick >= REPORT_INTERVAL_MS) {
            report_tick = 0;
            /* 功能3：每 5 秒上报，led 字段携带颜色索引，云端可见 */
            if (g_sensor_ok) {
                osal_printk("{\"temp\":%s,\"hum\":%u,\"led\":%d}\r\n",
                            g_temp_str, g_hum, g_color_idx);
            }
        }

        osal_msleep(POLL_INTERVAL_MS);
    }
}

static void oled_entry(void)
{
    osal_task *taskid;
    osal_kthread_lock();
    taskid = osal_kthread_create((osal_kthread_handler)OledTask, NULL, "OledTask", OLED_TASK_STACK_SIZE);
    if (taskid == NULL) {
        osal_kthread_unlock();
        osal_printk("[main] create OledTask failed\r\n");
        return;
    }
    osal_kthread_set_priority(taskid, OLED_TASK_PRIO);
    osal_kthread_unlock();
}

app_run(oled_entry);
