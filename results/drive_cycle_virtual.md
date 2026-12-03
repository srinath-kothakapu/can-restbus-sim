## Cycle times on virtual:demo, 19 s run

| Message | ID | Sender | Expected (ms) | Frames | Mean (ms) | Min (ms) | Max (ms) | Jitter σ (ms) | Deviation | Gaps > 3 cycles |
|---|---|---|---|---|---|---|---|---|---|---|
| EMS_Engine | 0x100 | EMS | 10 | 1901 | 10.00 | 6.63 | 13.39 | 0.21 | -0.00 % | 0 |
| ESP_WheelSpeed | 0x1A0 | ESP | 20 | 851 | 19.99 | 12.43 | 22.41 | 0.33 | -0.04 % | 1 |
| BCM_Status | 0x2F0 | BCM | 100 | 191 | 100.00 | 97.59 | 102.29 | 0.36 | -0.00 % | 0 |
| IC_Status | 0x3C0 | IC | 100 | 191 | 100.00 | 98.02 | 102.03 | 0.27 | +0.00 % | 0 |

Periods longer than 3 cycle times are counted as gaps and left out of mean/min/max/jitter.

## Scenario timeline

```text
t=  0.5 s  BCM_Status.IgnitionState = 2, EMS_Engine.EngineSpeed = 800, EMS_Engine.CoolantTemp = 20  ->  DUT speed 0.0 km/h, warnings: none
t=  2.0 s  EMS_Engine.EngineSpeed = 2200, EMS_Engine.ThrottlePos = 30, ESP_WheelSpeed.VehicleSpeed = 50  ->  DUT speed 50.0 km/h, warnings: none
t=  4.0 s  ESP_WheelSpeed.VehicleSpeed = 87.5, EMS_Engine.CoolantTemp = 85  ->  DUT speed 87.5 km/h, warnings: none
t=  6.0 s  stop ECU ESP  ->  DUT speed 87.5 km/h, warnings: Warn_ESP_Timeout
t=  8.0 s  start ECU ESP  ->  DUT speed 87.5 km/h, warnings: none
t= 10.0 s  fault crc on EMS_Engine  ->  DUT speed 87.5 km/h, warnings: Warn_EMS_Timeout, Warn_E2E_Error
t= 12.0 s  clear faults on EMS_Engine  ->  DUT speed 87.5 km/h, warnings: Warn_E2E_Error
t= 14.0 s  BCM_Status.DoorOpen_FL = 1  ->  DUT speed 87.5 km/h, warnings: DoorWarning
t= 15.0 s  BCM_Status.DoorOpen_FL = 0, ESP_WheelSpeed.VehicleSpeed = 0, ESP_WheelSpeed.BrakePedal = 1  ->  DUT speed 0.0 km/h, warnings: none
t= 17.0 s  BCM_Status.IgnitionState = 0, EMS_Engine.EngineSpeed = 0  ->  DUT speed 0.0 km/h, warnings: none
```
