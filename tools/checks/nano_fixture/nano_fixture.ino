/*
 * DS213 decoder fixture for a classic 5 V ATmega328P Arduino Nano.
 *
 * Fixed wiring (no external peripherals):
 *   Nano D2 -> DS213 CH A (UART TX or SPI MOSI)
 *   Nano D3 -> DS213 CH B (SPI MISO)
 *   Nano D4 -> DS213 CH C (SPI/I2C clock)
 *   Nano D5 -> DS213 CH D (SPI CS or I2C SDA)
 *   Nano GND -> DS213 GND
 *
 * The USB serial control channel is 115200 8N1. After reset the pattern
 * generator is disarmed. Send one command followed by newline:
 *   U  repeated 9600 8N1 "DS213" bursts on D2
 *   S  repeated SPI mode-0 frames: MOSI A5, MISO 5A, CLK D4, CS D5
 *   I  repeated I2C-like frames: address A0 ACK, data 39 NAK, SCL D4, SDA D5
 *   Q  stop all activity and return to idle levels
 *
 * D0/D1 are reserved for the Nano USB serial interface and are never used as
 * fixture pattern outputs. This fixture intentionally drives the I2C ACK/NAK
 * bits itself; no pull-up, target, or other external peripheral is required.
 */

#include <Arduino.h>

static const uint8_t PIN_UART = 2;  // DS213 CH A / SPI MOSI
static const uint8_t PIN_MISO = 3;  // DS213 CH B
static const uint8_t PIN_CLK  = 4;  // DS213 CH C / I2C SCL
static const uint8_t PIN_CS   = 5;  // DS213 CH D / I2C SDA

static const uint8_t BIT_UART = _BV(2);
static const uint8_t BIT_MISO = _BV(3);
static const uint8_t BIT_CLK  = _BV(4);
static const uint8_t BIT_CS   = _BV(5);
static const uint8_t FIXTURE_MASK = BIT_UART | BIT_MISO | BIT_CLK | BIT_CS;

enum FixtureMode : uint8_t { MODE_OFF, MODE_UART, MODE_SPI, MODE_I2C };
static FixtureMode mode = MODE_OFF;
static uint32_t nextBurstUs = 0;

static inline void setPort(uint8_t highMask, uint8_t lowMask = 0) {
  PORTD = (uint8_t)((PORTD & (uint8_t)~(lowMask & FIXTURE_MASK)) |
                   (highMask & FIXTURE_MASK));
}

static void idlePins() {
  // UART idle-high, SPI clock low/CS high, I2C released-high SDA/SCL.
  setPort(BIT_UART | BIT_CS, BIT_MISO | BIT_CLK);
  pinMode(PIN_UART, OUTPUT);
  pinMode(PIN_MISO, OUTPUT);
  pinMode(PIN_CLK, OUTPUT);
  pinMode(PIN_CS, OUTPUT);
}

static void disarmPins() {
  mode = MODE_OFF;
  // Inputs with pull-ups disabled: no driven pattern remains after Q/reset.
  digitalWrite(PIN_UART, LOW);
  digitalWrite(PIN_MISO, LOW);
  digitalWrite(PIN_CLK, LOW);
  digitalWrite(PIN_CS, LOW);
  pinMode(PIN_UART, INPUT);
  pinMode(PIN_MISO, INPUT);
  pinMode(PIN_CLK, INPUT);
  pinMode(PIN_CS, INPUT);
}

static void uartByte(uint8_t value) {
  // 9600 baud is 104 us/bit. Start, 8 data bits LSB-first, stop.
  PORTD &= (uint8_t)~BIT_UART;
  delayMicroseconds(104);
  for (uint8_t bit = 0; bit < 8; ++bit) {
    if (value & (1u << bit)) PORTD |= BIT_UART;
    else PORTD &= (uint8_t)~BIT_UART;
    delayMicroseconds(104);
  }
  PORTD |= BIT_UART;
  delayMicroseconds(104);
}

static void uartBurst() {
  static const uint8_t text[] = "DS213";
  for (uint8_t i = 0; i < sizeof(text) - 1; ++i) uartByte(text[i]);
  delayMicroseconds(1000);
}

static void spiByte(uint8_t mosi, uint8_t miso) {
  for (int8_t bit = 7; bit >= 0; --bit) {
    uint8_t high = 0;
    if (mosi & (1u << bit)) high |= BIT_UART;
    if (miso & (1u << bit)) high |= BIT_MISO;
    setPort(high, (uint8_t)(BIT_UART | BIT_MISO));
    delayMicroseconds(8);       // data setup, CPOL=0
    setPort(BIT_CLK, 0);        // rising edge: decoder samples here
    delayMicroseconds(8);
    setPort(0, BIT_CLK);
  }
}

static void spiBurst() {
  setPort(0, BIT_CLK | BIT_UART | BIT_MISO);
  setPort(0, BIT_CS);           // CS active low
  spiByte(0xA5, 0x5A);
  setPort(BIT_CS, BIT_CLK | BIT_UART | BIT_MISO); // CS idle high
  delayMicroseconds(500);
}

static void i2cLow(uint8_t pin) {
  if (pin == PIN_CLK) PORTD &= (uint8_t)~BIT_CLK;
  else PORTD &= (uint8_t)~BIT_CS;
  pinMode(pin, OUTPUT);
}

static void i2cHigh(uint8_t pin) {
  // Isolated test leads: use a deterministic push-pull high, no peripheral needed.
  pinMode(pin, OUTPUT);
  if (pin == PIN_CLK) PORTD |= BIT_CLK;
  else PORTD |= BIT_CS;
}

static void i2cClock() {
  i2cHigh(PIN_CLK);
  delayMicroseconds(12);
  i2cLow(PIN_CLK);
  delayMicroseconds(12);
}

static void i2cBit(bool one) {
  if (one) i2cHigh(PIN_CS); else i2cLow(PIN_CS);
  i2cClock();
}

static void i2cByte(uint8_t value) {
  for (int8_t bit = 7; bit >= 0; --bit) i2cBit((value & (1u << bit)) != 0);
}

static void i2cAck(bool ack) {
  // ACK is low; NAK is released high. This fixture supplies both deliberately.
  if (ack) i2cLow(PIN_CS); else i2cHigh(PIN_CS);
  i2cClock();
}

static void i2cBurst() {
  i2cHigh(PIN_CLK);
  i2cHigh(PIN_CS);
  delayMicroseconds(20);
  i2cLow(PIN_CS);               // START while SCL is high
  delayMicroseconds(12);
  i2cLow(PIN_CLK);
  i2cByte(0xA0);                // 0x50 write address, as seen by decoder
  i2cAck(true);
  i2cByte(0x39);
  i2cAck(false);
  i2cLow(PIN_CS);
  i2cHigh(PIN_CLK);
  delayMicroseconds(12);
  i2cHigh(PIN_CS);              // STOP while SCL is high
  delayMicroseconds(500);
}

static void arm(FixtureMode next) {
  disarmPins();
  idlePins();
  mode = next;
  nextBurstUs = micros();
}

static void commandChar(char c) {
  if (c == 'U' || c == 'u') arm(MODE_UART);
  else if (c == 'S' || c == 's') arm(MODE_SPI);
  else if (c == 'I' || c == 'i') arm(MODE_I2C);
  else if (c == 'Q' || c == 'q') disarmPins();
  else if (c == '?') Serial.println(F("NANO_FIXTURE 1"));
}

void setup() {
  Serial.begin(115200);
  disarmPins();
}

void loop() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c != '\r' && c != '\n' && c != ' ') commandChar(c);
  }
  if (mode == MODE_OFF) return;
  // Each burst is short and deterministic; the gap makes trigger alignment easy.
  if ((int32_t)(micros() - nextBurstUs) >= 0) {
    if (mode == MODE_UART) uartBurst();
    else if (mode == MODE_SPI) spiBurst();
    else if (mode == MODE_I2C) i2cBurst();
    nextBurstUs = micros() + ((mode == MODE_UART) ? 1000UL : 500UL);
  }
}
