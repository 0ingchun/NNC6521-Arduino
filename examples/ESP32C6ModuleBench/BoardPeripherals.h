#pragma once
// Confirmed module wiring only. IMU and battery wiring are not yet specified.
static uint8_t boardLedRgb[3] = {128, 128, 128};
void setBoardLed(uint8_t red, uint8_t green, uint8_t blue) {
  rgbLedWrite(19, red, green, blue);
  boardLedRgb[0]=red; boardLedRgb[1]=green; boardLedRgb[2]=blue;
}
void reportBoard(uint32_t id) {
  CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"board_protocol\":1,\"variant\":\"c6-module-bench-external-hv\",\"capabilities\":{\"led\":true,\"imu\":false,\"battery\":false},\"led_pin\":19,\"led_rgb\":[%u,%u,%u],\"power_source\":\"external\",\"boost_always_on\":false,\"chip_en_pin\":%u,\"boost_pin\":%u,\"boost_level\":%d,\"chip_en_level\":%d}\n",
      (unsigned long)id, unsigned(boardLedRgb[0]), unsigned(boardLedRgb[1]), unsigned(boardLedRgb[2]), unsigned(ENABLE_PIN), unsigned(BOOST_PIN), digitalRead(BOOST_PIN), digitalRead(ENABLE_PIN));
}
bool boardPeripheralCommand(uint32_t id, const char *cmd, const uint32_t *args, uint8_t count) {
  if (!strcmp(cmd,"BOARDINFO") || !strcmp(cmd,"BOOSTINFO")) {
    if (count) reply(id,false,"Invalid argument"); else reportBoard(id);
    return true;
  }
  if (!strcmp(cmd,"BOARDLED")) {
    if (count!=3 || args[0]>255 || args[1]>255 || args[2]>255) {
      reply(id,false,"Invalid argument"); return true;
    }
    setBoardLed(args[0],args[1],args[2]); reportBoard(id); return true;
  }
  return false;
}
