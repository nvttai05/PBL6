#pragma once
#include <stdint.h>

// Widen only after verifying the actual motor, driver and supply.
#ifndef ROBONOSE_PWM_MIN
#define ROBONOSE_PWM_MIN 80
#endif
#ifndef ROBONOSE_PWM_MAX
#define ROBONOSE_PWM_MAX 80
#endif
#ifndef ROBONOSE_PWM_STEP
#define ROBONOSE_PWM_STEP 1
#endif

namespace Config {
constexpr unsigned PWM_DEFAULT=80, PWM_MIN=ROBONOSE_PWM_MIN, PWM_MAX=ROBONOSE_PWM_MAX, PWM_STEP=ROBONOSE_PWM_STEP;
static_assert(PWM_MIN>0 && PWM_MIN<=PWM_DEFAULT && PWM_MAX>=PWM_DEFAULT && PWM_MAX<=100 &&
              PWM_STEP>0 && PWM_STEP<=100 && (PWM_DEFAULT-PWM_MIN)%PWM_STEP==0 &&
              (PWM_MAX-PWM_MIN)%PWM_STEP==0, "Invalid approved PWM bounds");
constexpr bool validPwm(unsigned pct) {
    return pct>=PWM_MIN && pct<=PWM_MAX && (pct-PWM_MIN)%PWM_STEP==0;
}
constexpr uint8_t BME_SDA=8, BME_SCL=9, ADS_SDA=10, ADS_SCL=11;
constexpr uint8_t ADS_ADDRESS=0x48, BME_PREFERRED_ADDRESS=0x77;
constexpr uint32_t I2C_HZ=100000, SAMPLE_INTERVAL_MS=1000, SERIAL_BAUD=115200;
constexpr uint16_t I2C_TIMEOUT_MS=50;
constexpr uint16_t BME_HEATER_TEMP_C=300, BME_HEATER_DURATION_MS=100;
constexpr uint8_t PUMP_PIN=5, VALVE_PIN=4, PUMP_PWM_CHANNEL=0;
constexpr bool PUMP_ACTIVE_HIGH=true, VALVE_ACTIVE_HIGH=true;
constexpr uint32_t PUMP_PWM_HZ=1000, CONTROL_TIMEOUT_MS=15000;
constexpr const char* FIRMWARE_VERSION="3.2.0";
constexpr const char* FIRMWARE_REVISION="pump_pwm_monitor.v5";
constexpr const char* SCHEMA="robonose.dataset.v1";
constexpr const char* PROTOCOL="robonose.usb.v1";
constexpr const char* PROFILE="s3_bringup_300_100_t2h2p4.v1";
constexpr const char* CHANNEL_MAP="A0=tgs2602,A1=mq3_1,A2=mq135_2,A3=mq3_2";
constexpr const char* ANALOG_NAMES[]={"tgs2602","mq3_1","mq135_2","mq3_2"};
constexpr unsigned MAX_FRAME=8192, MAX_COMMAND=192;
constexpr unsigned SERIAL_TX_BUFFER_BYTES=2*MAX_FRAME, SERIAL_RX_BUFFER_BYTES=1024;
static_assert(SERIAL_TX_BUFFER_BYTES>=MAX_FRAME,"USB TX buffer must hold a complete frame");
}
