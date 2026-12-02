// Example testing sketch for various DHT humidity/temperature sensors
// Written by ladyada, public domain

// REQUIRES the following Arduino libraries:
// - DHT Sensor Library: https://github.com/adafruit/DHT-sensor-library
// - Adafruit Unified Sensor Lib: https://github.com/adafruit/Adafruit_Sensor

#include "DHT.h"

#define DHTPIN1 2
#define DHTPIN2 3
#define DHTPIN3 4
#define DHTPIN4 5
#define DHTPIN5 6
#define DHTPIN6 7
// Digital pin connected to the DHT sensor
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
// Connect pin 4 (on the right) of the sensor to GROUND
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
DHT dht6(DHTPIN6, DHTTYPE);

void setup() {
  Serial.begin(9600);
  // Serial.println(F("DHTxx test!"));

  dht1.begin();
  dht2.begin();
  dht3.begin();
  dht4.begin();
  dht5.begin();
  dht6.begin();
}

void loop() {
  
  if(Serial.available() > 0)
  {
    char data = Serial.read();
    char str[2];
    str[0] = data;
    str[1] = '\0';
    //Serial.print(str);

    if( str[0] == '1' )
    {
      // Reading temperature or humidity takes about 250 milliseconds!
      // Sensor readings may also be up to 2 seconds 'old' (its a very slow sensor)
      float h1 = dht1.readHumidity();
      float h2 = dht2.readHumidity();
      float h3 = dht3.readHumidity();
      float h4 = dht4.readHumidity();
      float h5 = dht5.readHumidity();
      float h6 = dht6.readHumidity();
      // Read temperature as Celsius (the default)
      float t1 = dht1.readTemperature();
      float t2 = dht2.readTemperature();
      float t3 = dht3.readTemperature();
      float t4 = dht4.readTemperature();
      float t5 = dht5.readTemperature();
      float t6 = dht6.readTemperature();
      
      // Check if any reads failed and exit early (to try again).
      if (isnan(h1) || isnan(t1)) {
        Serial.println(F("Failed to read from DHT1 sensor!"));
        return;
      }
      if (isnan(h2) || isnan(t2)) {
        Serial.println(F("Failed to read from DHT2 sensor!"));
        return;
      }
      if (isnan(h3) || isnan(t3)) {
        Serial.println(F("Failed to read from DHT3 sensor!"));
        return;
      }
      if (isnan(h4) || isnan(t4)) {
        Serial.println(F("Failed to read from DHT4 sensor!"));
        return;
      }
      if (isnan(h5) || isnan(t5)) {
        Serial.println(F("Failed to read from DHT5 sensor!"));
        return;
      }
      if (isnan(h6) || isnan(t6)) {
        Serial.println(F("Failed to read from DHT6 sensor!"));
        return;
      }
            
      Serial.print(h1);
      Serial.print(" ");
      Serial.print(h2);
      Serial.print(" ");
      Serial.print(h3);
      Serial.print(" ");
      Serial.print(h4);
      Serial.print(" ");
      Serial.print(h5);
      Serial.print(" ");
      Serial.print(h6);
      Serial.print(" ");
      Serial.print(t1);
      Serial.print(" ");
      Serial.print(t2);
      Serial.print(" ");
      Serial.print(t3);
      Serial.print(" ");
      Serial.print(t4);
      Serial.print(" ");
      Serial.print(t5);
      Serial.print(" ");
      Serial.println(t6);
    }
  }
}
