# 温室育苗温湿度上云系统

基于 **星闪 WS63E 开发板 + AHT20 温湿度传感器 +华为云 IoTDA** 的物联网期末项目。开发板采集温湿度并在 OLED 上实时显示，按键控制核心板 RGB 三色灯换色，同时每 5 秒把数据上报到华为云，手机/电脑打开控制台即可看到实时数值。

> 安全提示：本仓库**不含任何真实华为云密钥**。所有连接参数均已在 `03_华为云配置/*.example` 中脱敏为占位符，请自行填写，切勿提交填好的真实文件。

---

## 一、项目实现的三个功能

| 功能 | 说明 |
|---|---|
| ① 读出来、显示出来 | AHT20 通过 I²C 每 1 秒采集一次温湿度，OLED 屏实时刷新（`T:xx.xC H:xx%`），环境变化数字跟着变 |
| ② 按一下、灯就变 | GPIO8 按键带 50ms 消抖，每按一次核心板 SK6805 RGB 灯循环换色：灭 → 红 → 绿 → 蓝 → 灭；屏幕不再显示 ON/OFF 文字 |
| ③ 传上去、看得见 | 开发板每 5 秒从串口输出 JSON，电脑上的桥接程序读取串口并通过 MQTT over TLS 上报华为云 IoTDA，控制台实时刷新；屏幕与云端共用同一份数据，数值一致 |

## 二、目录结构

```
github-repo/
├── README.md                         本文件
├── 01_固件源码/
│   └── helloworld_oled/helloworld.c  开发板主程序（传感器+OLED+按键RGB+串口上报）
├── 02_上云程序/
│   ├── bridge_daemon.py              守护进程：读串口 JSON → 上报 IoTDA（含断线重连、自愈）
│   ├── bridge_supervisor.py          常驻监护人：每分钟自检，守护进程挂了自动拉起
│   ├── board_bridge.py               基础版串口→MQTT 桥接
│   ├── greenhouse.py                 纯模拟温湿度上报（无硬件时演示用）
│   ├── burn_retry.py / burn_watch.py / burn_auto.py   固件烧录辅助脚本
│   ├── launch_edge.py / nav_iotda.py 浏览器自动打开华为云控制台（调试用）
│   ├── requirements.txt              Python 依赖
│   └── 启动温室上云.bat               Windows 一键启动脚本
├── 03_华为云配置/
│   ├── .env.greenhouse.example       温室设备连接参数模板（脱敏）
│   └── .env.demo.example             智慧路灯设备连接参数模板（脱敏）
├── 04_文档/
│   ├── 温室育苗温湿度上云方案说明.docx
│   ├── 温湿度上云项目-7人5分钟讲解稿.docx   （另有 6 人 / 4 人版本）
│   └── 智慧路灯MQTT上报与命令下发-操作指南.html
└── 05_图片素材/
    ├── 接线照片.jpg                  核心板 + OLED + AHT20 实物接线
    └── 云端数据截图.png               IoTDA 控制台设备在线、实时数据
```

## 三、硬件接线

| 模块 | 引脚 / 接口 |
|---|---|
| AHT20 温湿度 | I²C，SCL=GPIO15，SDA=GPIO16，400kHz |
| OLED (SSD1306) | 与 AHT20 共用 I²C 总线 |
| 按键 | GPIO8（上拉输入，下降沿触发，OLED 扩展板 SWITCH 网络） |
| RGB 三色灯 | 核心板板载 SK6805，GPIO5（单总线 GRB） |

## 四、华为云 IoTDA 配置（简述）

1. 开通 **设备接入 IoTDA** 实例（免费基础版即可）。
2. 创建产品 `Greenhouse`，自定义服务 `Terminal`，添加属性：`temp`（decimal）、`hum`（int）。
3. 注册设备 `greenhouse01`，认证方式选「密钥」，保存 `deviceId` 与 `deviceSecret`。
4. 在设备详情页查看 MQTT 连接参数：接入域名、`clientId`、端口 8883（MQTT over TLS）。
5. 按 `03_华为云配置/.env.greenhouse.example` 的格式填写参数（本地另存为 `.env.greenhouse`）。

设备上报的 Topic 使用 IoTDA 预置 Topic：`$oc/devices/{device_id}/sys/properties/report`。

## 五、运行步骤

**1. 编译烧录固件（需要 HiSpark Studio / WS63 SDK）**

把 `01_固件源码/helloworld_oled/helloworld.c` 放回 SDK 对应目录，编译生成固件包，用烧录工具烧录：
- 启动烧录 → 按提示按板子 RESET → 下载完成后再按一次 RESET 启动新固件。

**2. 电脑端启动上云桥接**

```bash
pip install -r 02_上云程序/requirements.txt
# 填写好 .env.greenhouse 后
python 02_上云程序/bridge_daemon.py
```

或直接双击 `02_上云程序/启动温室上云.bat`。`bridge_supervisor.py` 可作为常驻监护，守护进程意外退出时自动拉起。

**3. 查看云端数据**

打开华为云 IoTDA 控制台 → 设备 → Greenhouse01 → 设备信息，即可看到实时刷新的 temp / hum。

## 六、主要技术点（答辩重点）

- **线程创建加锁**：`osal_kthread_lock()/unlock()` 包住任务创建与优先级设置，解决黑屏空指针崩溃。
- **按键消抖状态机**：连续 5 次（50ms）电平一致才认一次，一次按下只换一次色。
- **SK6805 单总线驱动**：关中断保证时序，按 GRB 顺序发送 24 位颜色；循环换色 `g_color_idx = (g_color_idx + 1) % 4`。
- **数据一致性**：屏幕显示与云端上报共用同一份全局数据，数值不会打架。
- **进程自愈**：监护人定期自检，守护进程崩溃后自动重启，实现「插板即上云」。

## 七、环境

- 硬件：WS63E 星闪开发板、AHT20、SSD1306 OLED、SK6805 RGB
- 固件：LiteOS，HiSpark Studio 工具链（riscv32）
- 上位机：Python 3 + paho-mqtt + pyserial
- 云端：华为云设备接入 IoTDA（标准版）
