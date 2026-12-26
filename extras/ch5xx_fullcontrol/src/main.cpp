#include <Arduino.h>
#include "../../../examples/FullControl/FullControl.ino"

int main() {
  initializeBridgeClock();
  setup();
  for (;;) loop();
}
