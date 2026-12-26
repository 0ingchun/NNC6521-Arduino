#pragma once
// Included after the staging variables and idle()/channel() helpers.
bool calibrationCommand(uint32_t id, const char *cmd, const uint32_t *a, uint8_t n) {
  if (!strcmp(cmd, "CALINFO") && n == 0) {
    if (!idle(id)) return true;
    const NNC6521::CalibrationInfo &c = chip.calibrationInfo();
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"layout\":%u,\"trim_source\":%u,\"valid1\":%d,\"valid2\":%d,\"ambiguous\":%d,\"trim\":[",
        (unsigned long)id, unsigned(c.layout), unsigned(c.trimSource), c.valid[0], c.valid[1], c.ambiguousLayout);
    for (uint8_t i=0;i<6;++i) { if(i) CONTROL_SERIAL.print(','); CONTROL_SERIAL.print(c.trim[i]); }
    CONTROL_SERIAL.printf("],\"source1\":%u,\"source2\":%u,\"repaired1\":%u,\"repaired2\":%u,\"current_pipeline\":1}\n",
        unsigned(c.coefficientSource[0]),unsigned(c.coefficientSource[1]),c.repairedPoints[0],c.repairedPoints[1]); return true;
  }
  if (!strcmp(cmd, "CALAPPLY") && (n == 3 || (n==5 && a[3]<=1 && a[4]<=1)) && channelOK(a[0]) && a[1]>=1 && a[1]<=128) {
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
    NNC6521::PreparedWaveform prepared;
    // The OTP model checks the requested current ceiling; raw APPLY is unchanged.
    if (!chip.prepareCurrentWaveform(channel(a[0]), samples[c], a[1], a[2], cfg, prepared,
        n==5 && a[3] ? NNC6521::CurrentPolicy::VendorCompatible : NNC6521::CurrentPolicy::FactoryOnly,n==5 && a[4]) ||
        !chip.applyPreparedWaveform(prepared)) {
      libraryReply(id, false); return true;
    }
    applied[c] = true;
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"calibrated\":%s,\"channel\":%lu,\"peak_ua\":%lu,\"coefficient_na\":%u,\"gain\":%u,\"source\":%u,\"clipped\":%s,\"modeled_peak_na\":%lu,\"samples\":[",
        (unsigned long)id,prepared.source==NNC6521::CoefficientSource::Factory?"true":"false", (unsigned long)a[0], (unsigned long)a[2], unsigned(prepared.coefficientNa), unsigned(16 >> (uint8_t(prepared.config.gain)>>4)),
        unsigned(prepared.source),prepared.clipped?"true":"false",(unsigned long)prepared.modeledPeakNanoamps);
    for(uint8_t i=0;i<a[1];++i) { if(i) CONTROL_SERIAL.print(','); CONTROL_SERIAL.print(prepared.samples[i]); }
    CONTROL_SERIAL.println("]}"); return true;
  }
  return false;
}
