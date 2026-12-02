/*************************************************** 
  This is a library for the Adafruit PT100/P1000 RTD Sensor w/MAX31865

  Designed specifically to work with the Adafruit RTD Sensor
  ----> https://www.adafruit.com/products/3328

  This sensor uses SPI to communicate, 4 pins are required to  
  interface
  Adafruit invests time and resources providing this open source code, 
  please support Adafruit and open-source hardware by purchasing 
  products from Adafruit!

  Written by Limor Fried/Ladyada for Adafruit Industries.  
  BSD license, all text above must be included in any redistribution
 ****************************************************/

#include <Adafruit_MAX31865.h>
#include "DHT.h"
#define DHTTYPE DHT22
#define DHTPIN1 13
// Use software SPI: CS, DI, DO, CLK
Adafruit_MAX31865 thermo1 = Adafruit_MAX31865(9, 10, 11, 12);
Adafruit_MAX31865 thermo2 = Adafruit_MAX31865( 2,  3,  4,  5);
Adafruit_MAX31865 thermo3 = Adafruit_MAX31865( 25,  24,  23,  22);
Adafruit_MAX31865 thermo4 = Adafruit_MAX31865( 33,  32,  31,  30);
Adafruit_MAX31865 thermo5 = Adafruit_MAX31865( 47,  46,  45,  44);

DHT dht1(DHTPIN1, DHTTYPE);
// use hardware SPI, just pass in the CS pin
//Adafruit_MAX31865 thermo = Adafruit_MAX31865(10);

// The value of the Rref resistor. Use 430.0 for PT100 and 4300.0 for PT1000
#define RREF      4300.0
// The 'nominal' 0-degrees-C resistance of the sensor
// 100.0 for PT100, 1000.0 for PT1000
#define RNOMINAL  1000.0


void setup() {
  Serial.begin(115200);
  //Serial.println("Adafruit MAX31865 PT1000 Sensor Test!");

  thermo1.begin(MAX31865_2WIRE);  // set to 2WIRE or 4WIRE as necessary
  thermo2.begin(MAX31865_2WIRE);  // set to 2WIRE or 4WIRE as necessary
  thermo3.begin(MAX31865_2WIRE);  // set to 2WIRE or 4WIRE as necessary
  thermo4.begin(MAX31865_2WIRE);  // set to 2WIRE or 4WIRE as necessary
  thermo5.begin(MAX31865_2WIRE);  // set to 2WIRE or 4WIRE as necessary
  dht1.begin();
}


void loop() {

  char data = Serial.read();
  char str[2];
  str[0] = data;
  str[1] = '\0';

  if( str[0] == '1' )
  {  
    uint16_t rtd1 = thermo1.readRTD();
    uint16_t rtd2 = thermo2.readRTD();
    uint16_t rtd3 = thermo3.readRTD();
    uint16_t rtd4 = thermo4.readRTD();
    uint16_t rtd5 = thermo5.readRTD();
    float h1 = dht1.readHumidity();
    float t1 = dht1.readTemperature();

    if( isnan(h1) || isnan(t1))
    {
        Serial.println(F("Failed to read from DHT1 sensor!"));
    }
    
    Serial.print(thermo1.temperature(RNOMINAL, RREF));  
    Serial.print(" ");
    Serial.print(thermo2.temperature(RNOMINAL, RREF));
    Serial.print(" ");
    Serial.print(thermo3.temperature(RNOMINAL, RREF));
    Serial.print(" ");
    Serial.print(thermo4.temperature(RNOMINAL, RREF));
    Serial.print(" ");
    Serial.print(thermo5.temperature(RNOMINAL, RREF));
    Serial.print(" ");
    Serial.print(h1);
    Serial.print(" ");
    Serial.print(t1);
    Serial.print("\n");
        
    // Check and print any faults
    uint8_t fault = thermo1.readFault() || thermo2.readFault() || thermo3.readFault() || thermo4.readFault();
    //uint8_t fault = thermo5.readFault() || thermo3.readFault() || thermo4.readFault();
    if (fault) {
      Serial.print("Fault 0x"); Serial.println(fault, HEX);
      if (fault & MAX31865_FAULT_HIGHTHRESH) {
       Serial.println("RTD High Threshold"); 
      }
      if (fault & MAX31865_FAULT_LOWTHRESH) {
        Serial.println("RTD Low Threshold"); 
     }
      if (fault & MAX31865_FAULT_REFINLOW) {
        Serial.println("REFIN- > 0.85 x Bias"); 
     }
      if (fault & MAX31865_FAULT_REFINHIGH) {
        Serial.println("REFIN- < 0.85 x Bias - FORCE- open"); 
      }
      if (fault & MAX31865_FAULT_RTDINLOW) {
        Serial.println("RTDIN- < 0.85 x Bias - FORCE- open"); 
      }
      if (fault & MAX31865_FAULT_OVUV) {
        Serial.println("Under/Over voltage"); 
      }
      thermo1.clearFault();
      thermo2.clearFault();
      thermo3.clearFault();
      thermo4.clearFault();
      thermo5.clearFault();
    }
  }
}
