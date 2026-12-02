#include <Arduino.h>
#include "BasicStepperDriver.h"

// Motor steps per revolution. Most steppers are 200 steps or 1.8 degrees/step
const int MOTOR_STEPS = 200;
// Set speed of rotation
const int RPM = 120;

// Using default step size. 1=full step, 2=half step, etc.
const int MICROSTEPS = 1;

// Define Arduino pins used.  Uses default full step
//const int DIR_PIN = 8;
//const int STEP_PIN = 9;

const int DIR_PIN = 2;
const int STEP_PIN = 5;

// Create stepper object in 2-wire basic configuration.  
BasicStepperDriver stepper(MOTOR_STEPS, DIR_PIN, STEP_PIN);

//===============================================================================
//  Initialization
//===============================================================================
void setup() {
    Serial.begin(115200);
    Serial.print("debug\n");
    stepper.begin(RPM, MICROSTEPS);  // Uses default full step mode
    Serial.print("motor initialized\n");
}
//===============================================================================
//  Main
//===============================================================================
void loop() {
    for(int x=0; x<5; x++)
    {
      Serial.println(x);
      stepper.rotate(360);  // 360 = degrees rotation
      Serial.print("here");
    }
    
    stepper.rotate(-360);   // Rotate once in opposite direction

    for(int i; i<200; i++){ // Rotate 1 step at a time, pause between steps
      stepper.move(1 * MICROSTEPS); // Steps are full steps
      delay(25);
      Serial.println(i);
    }
    delay(1000);
}
