# 智慧路灯 MQTT 数据上报与云端命令下发

基于华为云设备接入 IoTDA，用 Python + paho-mqtt 模拟一台智慧路灯，完成完整闭环：

1. **设备鉴权上线**：一机一密，MQTTS 8883 + TLSv1.2 + CA 证书
2. **数据上报**：每 10 秒上报一次光照强度 `BasicData.luminance`
3. **命令下发**：订阅 `LightControl.Switch`，按 `value=ON/OFF` 控制路灯
4. **命令响应**：向平台回复 `result_code=0`，避免同步命令超时

参考文档：<https://support.huaweicloud.com/qs-iothub/iot_05_00121.html>

---

## 一、控制台准备（与 MQTT.fx 步骤相同）

| 步骤 | 操作 |
|---|---|
| 创建产品 | 协议 MQTT，设备类型自定义 `StreetLamp` |
| 产品模型 | 服务 `BasicData` + 属性 `luminance`(int)；服务 `LightControl` + 命令 `Switch` + 参数 `value`(string, ON/OFF) |
| 注册设备 | 认证方式选"密钥"，保存 `deviceId` 与 `deviceSecret` |
| 获取参数 | 设备详情 →「MQTT 连接参数」→ 查看 `hostname` / `clientId` / `username` / `password` |
| 下载证书 | 控制台「证书资源」页下载对应 Region 的 CA 证书，保存为 `certs/ca.pem` |

> 服务 ID、属性名、命令名、参数名必须与代码中的常量（`SERVICE_DATA` / `PROP_LUMINANCE` 等）完全一致，否则平台无法解析。

## 二、安装依赖

```bash
cd smart_streetlight
pip install -r requirements.txt
```

## 三、配置

设置环境变量（Windows PowerShell 示例）：

```powershell
$env:IOTDA_HOST = "你的接入地址.iot-mqtts.cn-north-4.myhuaweicloud.com"
$env:IOTDA_PORT = "8883"
$env:IOTDA_DEVICE_ID = "你的设备ID"
$env:IOTDA_DEVICE_SECRET = "控制台显示的加密password"
$env:IOTDA_CA_CERT = "./certs/ca.pem"
$env:REPORT_INTERVAL = "10"
```

bash / macOS / Linux：

```bash
export IOTDA_HOST="..."
export IOTDA_PORT=8883
export IOTDA_DEVICE_ID="..."
export IOTDA_DEVICE_SECRET="..."
export IOTDA_CA_CERT="./certs/ca.pem"
```

也可以直接修改 `streetlight.py` 顶部"配置区"的默认值。

## 四、运行

```bash
# 离线模式：打印完整报文流程，无需账号，先验证格式
python streetlight.py --dry-run

# 连接真实平台
python streetlight.py
```

运行后预期输出：

```text
正在连接 xxx.iot-mqtts.cn-north-4.myhuaweicloud.com:8883 ...
连接鉴权成功，设备上线
已订阅命令 Topic：$oc/devices/{device_id}/sys/commands/#
上报光照强度：42 lux（当前关灯）
```

## 五、验证

- **数据上报**：设备详情 →「设备影子」中查看 `BasicData.luminance` 的最新值。
- **命令下发**：设备详情 →「云端下发」→ 命令下发 → `LightControl : Switch`，`value=ON`。
  MQTT.fx 或本程序会收到命令、打印日志、切换路灯状态并回复响应，控制台显示下发成功。

## 六、Topic 速查

| 方向 | Topic | 报文关键字段 |
|---|---|---|
| 上报属性 | `$oc/devices/{device_id}/sys/properties/report` | `services[].service_id`、`properties` |
| 订阅命令 | `$oc/devices/{device_id}/sys/commands/#` | `command_name`、`service_id`、`paras` |
| 命令响应 | `$oc/devices/{device_id}/sys/commands/response/request_id={request_id}` | `result_code=0`、`response_name`、`paras` |

## 七、常见问题

- **连接失败 rc=5**：鉴权失败，确认 `password` 用的是控制台「MQTT 连接参数」里的加密值，而不是原始密钥明文。
- **TLS 报错**：确认 CA 证书与 Region/实例版本匹配，且路径正确。
- **用 1883 明文端口**：把 `IOTDA_PORT=1883`，代码会自动关闭 TLS，无需证书（不推荐生产使用）。
- **命令下发超时**：确认程序在线且已成功订阅命令 Topic，并检查命令响应是否发出（`result_code=0`）。
