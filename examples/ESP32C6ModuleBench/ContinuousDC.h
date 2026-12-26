#pragma once
// Only a previously applied, single-point, single-polarity waveform can run indefinitely.
bool continuousDCCommand(uint32_t id, const char *cmd, const uint32_t *a, uint8_t n) {
  if (strcmp(cmd, "DCSTART")) return false;
  if (n != 1 || !channelOK(a[0])) { reply(id,false,"Invalid argument"); return true; }
  if (!idle(id)) return true;
  if (!outputArmed) { reply(id,false,"Output locked: ARM required"); return true; }
  uint8_t c = uint8_t(a[0]-1), count=0, lead=0;
  if (!applied[c]) { reply(id,false,"Apply waveform first"); return true; }
  const auto &cfg=staged[c];
  if (!chip.readRegister(NNC6521::Bank::Waveform, uint8_t(c*64+2), count) ||
      !chip.readRegister(NNC6521::Bank::General, 0x30, lead)) {
    libraryReply(id,false); return true;
  }
  if (count!=1 || cfg.asymmetric || cfg.positiveEnabled==cfg.negativeEnabled ||
      !cfg.sourceBEnabled || cfg.alternating || cfg.restTicks || cfg.silentTicks ||
      cfg.dischargeTicks || cfg.dischargePositive || cfg.dischargeNegative || !samples[c][0]) {
    reply(id,false,"DC requires one nonzero sample, one polarity, no gaps or discharge"); return true;
  }
  if (lead & 0x30) { reply(id,false,"DC requires lead-off disabled"); return true; }
  NNC6521::Status s;
  if (!chip.readStatus(s) || s.lowVoltage() || s.electrodeOff()) {
    reply(id,false,"Chip fault present"); return true;
  }
  bool ok=chip.start(channel(a[0]));
  if (ok) {
    active=true; continuousDc=true; heartbeatLost=false;
    heartbeatAt=startedAt=millis(); durationMs=0;
  }
  libraryReply(id,ok); return true;
}
