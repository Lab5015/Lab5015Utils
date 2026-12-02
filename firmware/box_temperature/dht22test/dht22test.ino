#include <DHT22.h>
//define pin data
#define pinDATA5 13 // SDA, or almost any other I/O pin
#define pinDATA4 12 // SDA, or almost any other I/O pin
#define pinDATA3 11 // SDA, or almost any other I/O pin
#define pinDATA2 10 // SDA, or almost any other I/O pin
#define pinDATA1 9  // SDA, or almost any other I/O pin

DHT22 dht225(pinDATA5);
DHT22 dht224(pinDATA4);
DHT22 dht223(pinDATA3);
DHT22 dht222(pinDATA2);
DHT22 dht221(pinDATA1);

void setup() {
  Serial.begin(115200); //1bit=10µs
  Serial.println("\ntest capteur DTH22");
}

void loop() {
  //Serial.println(dht22.debug()); //optionnal

  float t5 = dht225.getTemperature();
  float h5 = dht225.getHumidity();

  float t4 = dht224.getTemperature();
  float h4 = dht224.getHumidity();

  float t3 = dht223.getTemperature();
  float h3 = dht223.getHumidity();

  float t2 = dht222.getTemperature();
  float h2 = dht222.getHumidity();

  float t1 = dht221.getTemperature();
  float h1= dht221.getHumidity();

  //if (dht22.getLastError() != dht22.OK()) 
  //  Serial.println(dht22.getLastError());

  Serial.print("h5=");Serial.print(h5,2);Serial.print("\t");
  Serial.print("t5=");Serial.println(t5,2);
  Serial.print("h4=");Serial.print(h4,2);Serial.print("\t");
  Serial.print("t4=");Serial.println(t4,2);
  Serial.print("h3=");Serial.print(h3,2);Serial.print("\t");
  Serial.print("t3=");Serial.println(t3,2);
  Serial.print("h2=");Serial.print(h2,2);Serial.print("\t");
  Serial.print("t2=");Serial.println(t2,2);
  Serial.print("h1=");Serial.print(h1,2);Serial.print("\t");
  Serial.print("t1=");Serial.println(t1,2);
  delay(1000);
}
