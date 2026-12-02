// Example testing sketch for various DHT humidity/temperature sensors
// Written by ladyada, public domain

// REQUIRES the following Arduino libraries:
// - DHT Sensor Library: https://github.com/adafruit/DHT-sensor-library
// - Adafruit Unified Sensor Lib: https://github.com/adafruit/Adafruit_Sensor

#include "DHT.h"

#define DHTPIN1 3      // Digital pin connected to the DHT sensor
#define DHTPIN2 4      // Digital pin connected to the DHT sensor
#define DHTPIN3 5      // Digital pin connected to the DHT sensor
#define DHTPIN4 12     // Digital pin connected to the DHT sensor
#define DHTPIN5 13     // Digital pin connected to the DHT sensor
// Feather HUZZAH ESP8266 note: use pins 3, 4, 5, 12, 13 or 14 --
// Pin 15 can work but DHT must be disconnected during program upload.

// Uncomment whatever type you're using!
//#define DHTTYPE DHT11   // DHT 11
#define DHTTYPE DHT22   // DHT 22  (AM2302), AM2321
//#define DHTTYPE DHT21   // DHT 21 (AM2301)

// Connect pin 1 (on the left) of the sensor to +5V
// NOTE: If using a board with 3.3V logic like an Arduino Due connect pin 1
// to 3.3V instead of 5V!
// Connect pin 2 of the sensor to whatever your DHTPIN is
// Connect pin 3 (on the right) of the sensor to GROUND (if your sensor has 3 pins)
// Connect pin 4 (on the right) of the sensor to GROUND and leave the pin 3 EMPTY (if your sensor has 4 pins)
// Connect a 10K resistor from pin 2 (data) to pin 1 (power) of the sensor

// Initialize DHT sensor.
// Note that older versions of this library took an optional third parameter to
// tweak the timings for faster processors.  This parameter is no longer needed
// as the current DHT reading algorithm adjusts itself to work on faster procs.
DHT dht1(DHTPIN1, DHTTYPE);
DHT dht2(DHTPIN2, DHTTYPE);
DHT dht3(DHTPIN3, DHTTYPE);
DHT dht4(DHTPIN4, DHTTYPE);
DHT dht5(DHTPIN5, DHTTYPE);

void setup() {
  Serial.begin(115200);
  
  dht1.begin();
  dht2.begin();
  dht3.begin();
  dht4.begin();
  dht5.begin();
}

void loop() {
  // Wait a few seconds between measurements.
  delay(3000);

  // Reading temperature or humidity takes about 250 milliseconds!
  // Sensor readings may also be up to 2 seconds 'old' (its a very slow sensor)
  
  float h1 = dht1.readHumidity();
  float t1 = dht1.readTemperature();

  float h2 = dht2.readHumidity();
  float t2 = dht2.readTemperature();
  
  float h3 = dht3.readHumidity();
  float t3 = dht3.readTemperature();
  
  float h4 = dht4.readHumidity();
  float t4 = dht4.readTemperature();
  
  float h5 = dht5.readHumidity();
  float t5 = dht5.readTemperature();

  if (isnan(t1)) {
    t1 = -999.;
  }
  if (isnan(t2)) {
    t2 = -999.;
  }
  if (isnan(t3)) {
    t3 = -999.;
  }
  if (isnan(t4)) {
    t4 = -999.;
  }
  if (isnan(t5)) {
    t5 = -999.;
  }

  if (isnan(h1)) {
    h1 = -999.;
  }
  if (isnan(h2)) {
    h2 = -999.;
  }
  if (isnan(h3)) {
    h3 = -999.;
  }
  if (isnan(h4)) {
    h4 = -999.;
  }
  if (isnan(h5)) {
    h5 = -999.;
  }
  
  Serial.print(t1);
  Serial.print(F(" "));
  Serial.print(h1);
  Serial.print(F(" "));
  Serial.print(t2);
  Serial.print(F(" "));
  Serial.print(h2);
  Serial.print(F(" "));
  Serial.print(t3);
  Serial.print(F(" "));
  Serial.print(h3);
  Serial.print(F(" "));
  Serial.print(t4);
  Serial.print(F(" "));
  Serial.print(h4);
  Serial.print(F(" "));
  Serial.print(t5);
  Serial.print(F(" "));
  Serial.println(h5);
}
