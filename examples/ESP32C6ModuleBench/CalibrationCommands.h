#pragma once
// Included after the staging variables and idle()/channel() helpers.
bool calibrationCommand(uint32_t id, const char *cmd, const uint32_t *a, uint8_t n) {
  if (!strcmp(cmd, "CALINFO") && n == 0) {
    if (!idle(id)) return true;
    const NNC6521::CalibrationInfo &c = chip.calibrationInfo();
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"layout\":%u,\"trim_source\":%u,\"valid1\":%d,\"valid2\":%d,\"ambiguous\":%d,\"trim\":[",
        (unsigned long)id, unsigned(c.layout), unsigned(c.trimSource), c.valid[0], c.valid[1], c.ambiguousLayout);
    for (uint8_t i=0;i<6;++i) { if(i) CONTROL_SERIAL.print(','); CONTROL_SERIAL.print(c.trim[i]); }
    CONTROL_SERIAL.println("]}"); return true;
  }
  if (!strcmp(cmd, "CALAPPLY") && n == 3 && channelOK(a[0]) && a[1]>=1 && a[1]<=128) {
    if (!idle(id)) return true;
    const uint8_t c = uint8_t(a[0]-1);
    applied[c] = false;
    NNC6521::WaveformConfig cfg = staged[c];
    if (cfg.positiveShift || cfg.negativeShift || cfg.positiveOffset || cfg.negativeOffset ||
        a[2] < 1000 || a[2] > 100000 || a[2] > cfg.maxCurrentMicroamps) {
      reply(id, false, "Calibrated peak 1000..100000 uA; zero shifts/offsets required"); return true;
    }
    for (uint8_t i=0;i<a[1];++i) if (!(present[c][i/8] & (1 << (i%8)))) {
      reply(id, false, "Missing sample data"); return true;
    }
    uint8_t data[128]; uint16_t coefficient=0;
    // The OTP model checks the requested current ceiling; raw APPLY is unchanged.
    if (!chip.configureCalibratedWaveform(channel(a[0]), samples[c], a[1], a[2], cfg, data, coefficient)) {
      libraryReply(id, false); return true;
    }
    applied[c] = true;
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"calibrated\":true,\"channel\":%lu,\"peak_ua\":%lu,\"coefficient_na\":%u,\"gain\":%u,\"samples\":[",
        (unsigned long)id, (unsigned long)a[0], (unsigned long)a[2], unsigned(coefficient), unsigned(16 >> (uint8_t(cfg.gain)>>4)));
    for(uint8_t i=0;i<a[1];++i) { if(i) CONTROL_SERIAL.print(','); CONTROL_SERIAL.print(data[i]); }
    CONTROL_SERIAL.println("]}"); return true;
  }
  return false;
}
