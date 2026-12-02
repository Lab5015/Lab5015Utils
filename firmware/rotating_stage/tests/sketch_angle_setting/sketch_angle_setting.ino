#include <AccelStepper.h>


const int stepsPerRevolution = 200;
float targetAngle = 180;
unsigned int targetPos = int(targetAngle/360.*stepsPerRevolution);
//int targetPos = 60;
unsigned int speed = 800;

const byte enablePin = 9;

// Define the AccelStepper interface type:
#define MotorInterfaceType 2
// Create a new instance of the AccelStepper class:
AccelStepper stepper = AccelStepper(MotorInterfaceType, 3, 6);

 

//AccelStepper stepper(AccelStepper::DRIVER, 3, 6);

void setup()
{
   Serial.begin(115200);
   pinMode(enablePin, OUTPUT);
   digitalWrite(enablePin, LOW);
   stepper.setAcceleration(2000);
   stepper.setMaxSpeed(800);
   stepper.setSpeed(200);
   stepper.setCurrentPosition(0);
}

void loop()
{


  while (stepper.currentPosition() != targetPos) 
  {
    //stepper.setSpeed(speed);
    //stepper.moveTo(targetPos);
    stepper.setSpeed(speed);
    stepper.runSpeed();
    //Serial.println("current position: ");
    //Serial.println(stepper.currentPosition());
  }

  delay(2000);

  while (stepper.currentPosition() != 0) 
  {
    stepper.setSpeed(-speed);
    //stepper.moveTo(0);
    
    //stepper.runSpeed();
  }

  delay(2000);

   //static unsigned int index = 0;
   //if (x_stepper.run() == 0)
   //{
     // delay(250);
      //Serial.println(index);
      //x_stepper.moveTo(xArray[index]);
      //x_stepper.setMaxSpeed(xSpeeds[index]);

      //x_stepper.moveTo(targetAngle);
      //x_stepper.setMaxSpeed(speed);
      //index++;
      //if (index >= NUM_STEPS)
      //{
// /       / index = 0;
    //  }
   //}




}