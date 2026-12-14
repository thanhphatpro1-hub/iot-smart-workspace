#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_NeoPixel.h>

// Default Yolo:UNO (ESP32-S3) hardware pins from PROJECT_SPEC.md
constexpr uint8_t I2C_SDA_PIN = 11;
constexpr uint8_t I2C_SCL_PIN = 12;
constexpr uint8_t DHT20_I2C_ADDR = 0x38;

constexpr uint8_t LED_SINGLE_PIN = 48;    // On-board D13 single LED
constexpr uint8_t LED_NEOPIXEL_PIN = 45;  // On-board RGB NeoPixel
constexpr uint8_t NEOPIXEL_COUNT = 1;
constexpr uint8_t NEOPIXEL_BRIGHTNESS = 40;

constexpr uint32_t TEST_CYCLE_INTERVAL_MS = 5000;

Adafruit_NeoPixel rgbLed(NEOPIXEL_COUNT, LED_NEOPIXEL_PIN, NEO_GRB + NEO_KHZ800);

void scanI2CBus() {
    Serial.println("[TEST] Scanning I2C bus (SDA=GPIO11, SCL=GPIO12)...");
    uint8_t deviceCount = 0;
    bool dht20Found = false;

    for (uint8_t addr = 0x03; addr <= 0x77; ++addr) {
        Wire.beginTransmission(addr);
        uint8_t err = Wire.endTransmission();
        if (err == 0) {
            ++deviceCount;
            Serial.print("[I2C] Found device at address 0x");
            if (addr < 16) {
                Serial.print('0');
            }
            Serial.println(addr, HEX);
            if (addr == DHT20_I2C_ADDR) {
                dht20Found = true;
            }
        }
    }

    if (deviceCount == 0) {
        Serial.println("[I2C] No I2C devices detected on bus.");
    }

    if (dht20Found) {
        Serial.println(">>> [PASS] 0x38 (DHT20 FOUND) on SDA=GPIO11, SCL=GPIO12 <<<");
    } else {
        Serial.println(">>> [WARN] 0x38 (DHT20 NOT FOUND) - Check Grove I2C cable/pins <<<");
    }
}

void testSingleLed() {
    for (int i = 1; i <= 3; ++i) {
        digitalWrite(LED_SINGLE_PIN, HIGH);
        Serial.printf("[TEST] Single LED GPIO48 ON (%d/3)\n", i);
        delay(300);

        digitalWrite(LED_SINGLE_PIN, LOW);
        Serial.printf("[TEST] Single LED GPIO48 OFF (%d/3)\n", i);
        delay(300);
    }
}

void testNeoPixelLed() {
    Serial.println("[TEST] NeoPixel GPIO45 R/G/B/OFF sequence starting...");

    rgbLed.setPixelColor(0, rgbLed.Color(255, 0, 0));
    rgbLed.show();
    Serial.println("[TEST] NeoPixel GPIO45 R/G/B/OFF -> RED");
    delay(450);

    rgbLed.setPixelColor(0, rgbLed.Color(0, 255, 0));
    rgbLed.show();
    Serial.println("[TEST] NeoPixel GPIO45 R/G/B/OFF -> GREEN");
    delay(450);

    rgbLed.setPixelColor(0, rgbLed.Color(0, 0, 255));
    rgbLed.show();
    Serial.println("[TEST] NeoPixel GPIO45 R/G/B/OFF -> BLUE");
    delay(450);

    rgbLed.setPixelColor(0, rgbLed.Color(0, 0, 0));
    rgbLed.show();
    Serial.println("[TEST] NeoPixel GPIO45 R/G/B/OFF -> OFF");
    delay(250);
}

void setup() {
    Serial.begin(115200);
    unsigned long waitStart = millis();
    while (!Serial && (millis() - waitStart < 3000)) {
        delay(10);
    }

    pinMode(LED_SINGLE_PIN, OUTPUT);
    digitalWrite(LED_SINGLE_PIN, LOW);

    rgbLed.begin();
    rgbLed.setBrightness(NEOPIXEL_BRIGHTNESS);
    rgbLed.setPixelColor(0, rgbLed.Color(0, 0, 0));
    rgbLed.show();

    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);

    Serial.println("====================================================");
    Serial.println(" Yolo:UNO (ESP32-S3) Hardware Verification Firmware ");
    Serial.println("====================================================");
}

void loop() {
    static uint32_t cycle = 0;
    ++cycle;
    Serial.printf("\n--- Hardware Test Cycle #%lu (uptime=%lu ms) ---\n",
                  static_cast<unsigned long>(cycle),
                  static_cast<unsigned long>(millis()));

    scanI2CBus();
    testSingleLed();
    testNeoPixelLed();

    Serial.printf("[INFO] Waiting %lu ms before next cycle...\n",
                  static_cast<unsigned long>(TEST_CYCLE_INTERVAL_MS));
    delay(TEST_CYCLE_INTERVAL_MS);
}
