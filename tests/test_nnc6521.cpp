#include "NNC6521.h"
#include <cassert>
#include <cstdio>
#include <vector>
#include <utility>
SPIClass SPI;
static uint8_t pins[1024] = {};
static std::vector<unsigned int> waits;
static std::vector<std::pair<uint32_t, uint8_t> > pinWrites;
void pinMode(uint32_t, uint8_t) {}
void digitalWrite(uint32_t p, uint8_t v) { assert(p < 1024); pins[p] = v; pinWrites.push_back({p, v}); }
void delay(unsigned long) {}
void delayMicroseconds(unsigned int us) { waits.push_back(us); }
using Channel = NNC6521::Channel;
using Bank = NNC6521::Bank;
using Error = NNC6521::Error;

static void resetMock() { SPI = SPIClass(); waits.clear(); pinWrites.clear(); }
static void assertStopped() {
  assert(!(SPI.wave[1] & 1) && !(SPI.wave[0x41] & 1));
  assert(SPI.general[3] == 0);
  assert(!(SPI.general[0x41] & 8) && !(SPI.general[0x42] & 8));
}

static void testTransportAndBegin() {
  resetMock(); NNC6521 chip(10, 9, 8);
  assert(chip.begin()); assertStopped();
  assert(SPI.general[2] == 0 && SPI.general[1] == 1 && SPI.general[0x40] == 2);
  assert(SPI.beginCount == 1 && pins[9] == HIGH && pins[8] == HIGH && pins[10] == HIGH);
  assert(!chip.start(Channel::CH1) && chip.lastError() == Error::NotConfigured);
  SPI.frames.clear(); waits.clear(); pinWrites.clear();
  SPI.general[0x44] = 3;
  uint8_t v = 0;
  assert(chip.readRegister(Bank::General, 0x44, v) && v == 3);
  assert(SPI.frames[0] == std::vector<uint8_t>({0x44, 0, 0}));
  assert(waits == std::vector<unsigned int>({1, 1, 1}));
  assert(pinWrites.size() == 2 && pinWrites[0].second == LOW && pinWrites[1].second == HIGH);
  assert(chip.readRegister(Bank::Waveform, 0x4D, v));
  assert(SPI.frames.back() == std::vector<uint8_t>({0x4D, 0x40, 0}));
  for (uint8_t a : {uint8_t(4), uint8_t(0x3B), uint8_t(0x49)})
    assert(!chip.readRegister(Bank::General, a, v));
  assert(!chip.readRegister(Bank::Waveform, 0x0E, v));
  assert(!chip.readRegister(Bank::Waveform, 0x6F, v));
  assert(!chip.readRegister(static_cast<Bank>(1), 1, v));
  chip.end(); assertStopped(); assert(pins[9] == LOW);
  assert(!chip.start(Channel::CH1) && chip.lastError() == Error::NotInitialized);

  for (int stuck : {0, 255}) {
    resetMock(); SPI.stuck = stuck;
    NNC6521 absent(10, 9, 8);
    assert(!absent.begin() && absent.lastError() == Error::ReadbackMismatch);
    assert(pins[9] == LOW);
  }
  resetMock(); NNC6521 external(10);
  NNC6521::BeginOptions opts; opts.initializeSPI = false;
  assert(external.begin(opts) && SPI.beginCount == 0);
  opts.spiHz = 16000001; assert(!external.begin(opts));
  assert(external.lastError() == Error::InvalidArgument);
}

static void testWaveformAndLifecycle() {
  resetMock(); NNC6521 chip(10, 9); assert(chip.begin());
  uint8_t data[] = {0, 40, 80, 20};
  NNC6521::WaveformConfig c;
  c.restTicks = 0x1234; c.silentTicks = 0x123456;
  c.phaseDelayTicks = 0xABCD; c.positiveShift = 1; c.negativeShift = 8;
  c.positiveOffset = 1; c.negativeOffset = 2;
  assert(chip.configureWaveform(Channel::CH2, data, sizeof(data), c)); assertStopped();
  assert(SPI.wave[0x40] == 0x4F && SPI.wave[0x41] == 6 && SPI.wave[0x42] == 4);
  assert(SPI.wave[0x45] == 0x34 && SPI.wave[0x46] == 0x12);
  assert(SPI.wave[0x47] == 0x56 && SPI.wave[0x48] == 0x34 && SPI.wave[0x49] == 0x12);
  assert(SPI.wave[0x60] == 0xCD && SPI.wave[0x61] == 0xAB);
  assert(SPI.wave[0x64] == 0x81 && SPI.wave[0x62] == 0x88 && SPI.wave[0x71] == 0x40);
  for (size_t i = 0; i < sizeof(data); ++i) assert(SPI.ram[1][i] == data[i]);
  bool sawAddress = false, sawData = false;
  for (const auto &f : SPI.frames) {
    if (f == std::vector<uint8_t>({0x43, 0xC0, 1, 0})) sawAddress = true;
    if (f == std::vector<uint8_t>({0x44, 0xC0, 40, 0})) sawData = true;
  }
  assert(sawAddress && sawData);
  assert(chip.start(Channel::CH2));
  assert(chip.isRunning(Channel::CH2) && SPI.wave[0x41] == 7 && SPI.general[0x42] == 9);
  size_t frames = SPI.frames.size();
  assert(!chip.configureWaveform(Channel::CH1, data, 4, c) && chip.lastError() == Error::Busy);
  assert(SPI.frames.size() == frames);
  assert(!chip.setClock(2));
  assert(chip.stop(Channel::CH2)); assertStopped();
  assert(chip.configureWaveform(Channel::CH1, data, 4, c));
  assert(chip.startSynchronized());
  assert(SPI.general[3] == 1 && !(SPI.wave[1] & 1) && !(SPI.wave[0x41] & 1));
  assert(chip.isRunning(Channel::CH1) && chip.isRunning(Channel::CH2));
  assert(chip.stop(Channel::CH1)); assertStopped();
  assert(!chip.isRunning(Channel::CH2));
  assert(chip.writeRegisterUnsafe(Bank::General, 2, 3));
  assert(!chip.start(Channel::CH1) && chip.lastError() == Error::NotInitialized);
  assert(chip.writeRegisterUnsafe(Bank::Waveform, 0x31, 0x30));
  assert(SPI.frames.back() == std::vector<uint8_t>({0x31, 0xC0, 0x30, 0}));
  assert(chip.begin());
  assert(!chip.start(Channel::CH1) && chip.lastError() == Error::NotConfigured);
}

static void testBoundariesAndModes() {
  resetMock(); NNC6521 chip(10, 9); assert(chip.begin());
  uint8_t data[128] = {}; data[0] = 255;
  NNC6521::WaveformConfig c;
  auto reject = [&]() {
    size_t before = SPI.frames.size();
    assert(!chip.configureWaveform(Channel::CH1, data, 128, c));
    assert(chip.lastError() == Error::InvalidArgument && before == SPI.frames.size());
  };
  c.positiveOffset = 1; reject(); c.positiveOffset = 0;
  c.gain = NNC6521::Gain::X16; reject(); // 255 * 16 * 25.5uA = 104.04mA.
  c.gain = NNC6521::Gain::X1;
  c.maxCurrentMicroamps = 6502; reject(); c.maxCurrentMicroamps = 6503;
  assert(chip.configureWaveform(Channel::CH1, data, 128, c));
  c.positiveShift = 9; reject(); c.positiveShift = 0;
  c.silentTicks = 0x1000000; reject(); c.silentTicks = 0xFFFFFF;
  c.positiveTicks = 0; reject(); c.positiveTicks = 2;
  c.dischargePositive = true; reject();
  c.dischargeNegative = true;
  assert(chip.configureWaveform(Channel::CH1, data, 128, c) && SPI.wave[0x26] == 0xC0);
  c.dischargePositive = false;
  assert(chip.configureWaveform(Channel::CH2, data, 128, c) && SPI.wave[0x66] == 0x40);
  c.dischargeNegative = false;
  assert(chip.configureWaveform(Channel::CH2, data, 128, c) && SPI.wave[0x66] == 0);
  c.dischargeTicks = 64; reject(); c.dischargeTicks = 63;
  c.positiveEnabled = c.negativeEnabled = false; reject();
  c.positiveEnabled = c.negativeEnabled = true;
  assert(!chip.configureWaveform(Channel::CH1, nullptr, 1, c));
  assert(!chip.configureWaveform(Channel::CH1, data, 0, c));
  assert(!chip.configureWaveform(Channel::CH1, data, 129, c));
  assert(!chip.configureWaveform(static_cast<Channel>(2), data, 128, c));
  c.asymmetric = true;
  assert(!chip.configureWaveform(Channel::CH1, data, 64, c));
  c.negativeOffset = 255; // All negative samples are zero; check halves independently.
  assert(chip.configureWaveform(Channel::CH1, data, 128, c));
  assert(SPI.wave[1] == 0x46 && SPI.wave[2] == 64 && SPI.ram[0][0] == 255);
  c = NNC6521::WaveformConfig(); c.alternating = true;
  reject(); c.negativeEnabled = false; c.alternatingPeriodTicks = 100;
  c.alternatingSilentTicks = 20;
  assert(chip.configureWaveform(Channel::CH1, data, 128, c));
  assert(SPI.wave[0] == 0x5D && SPI.wave[0x2B] == 100 && SPI.wave[0x2D] == 20);
  uint32_t ticks = 0;
  assert(chip.microsecondsToTicks(1, ticks) && ticks == 2);
  assert(chip.setClock(7));
  assert(chip.microsecondsToTicks(64, ticks) && ticks == 1);
  assert(chip.setClock(0));
  assert(!chip.microsecondsToTicks(0xFFFFFFFFUL, ticks));
  assert(!chip.setClock(8));
}

static void testDetectionAndInterrupts() {
  resetMock(); NNC6521 chip(10, 9); assert(chip.begin());
  static_assert(static_cast<uint8_t>(NNC6521::LvdThreshold::V4_2)==static_cast<uint8_t>(NNC6521::LvdThreshold::Code0), "Legacy raw code preserved");
  static_assert(static_cast<uint8_t>(NNC6521::LvdThreshold::V3_0)==static_cast<uint8_t>(NNC6521::LvdThreshold::Code4), "Legacy raw code preserved");
  for(uint8_t code=0;code<=4;++code) {
    assert(chip.configureLowVoltage(false,static_cast<NNC6521::LvdThreshold>(code),false));
    assert(SPI.general[0x44]==code && !(SPI.general[0x40]&1) && !(SPI.general[0x52]&1));
  }
  assert(chip.configureLowVoltage(true, NNC6521::LvdThreshold::V3_3));
  assert(SPI.general[0x44] == 3 && SPI.general[0x40] == 3 && SPI.general[0x52] == 1);
  NNC6521::LeadOffConfig c;
  c.channelMask = 1; c.digitalThreshold = 0xABC; c.delayTicks = 0x12345678;
  c.vdac1 = 0x302;
  assert(chip.configureLeadOff(c));
  assert(SPI.general[0x30] == 0x10 && SPI.general[0x31] == 0xBC && SPI.general[0x32] == 0xA);
  assert(SPI.general[0x35] == 0x78 && SPI.general[0x36] == 0x56 &&
         SPI.general[0x37] == 0x34 && SPI.general[0x38] == 0x12);
  assert(SPI.general[0x41] == 0x16 && SPI.general[0x42] == 0);
  assert(SPI.general[0x45] == 2 && SPI.general[0x46] == 0x17);
  assert(SPI.general[0x52] == 1); // LVD retained; comparator interrupt disabled.
  assert(chip.configureWaveformInterrupt(Channel::CH1, true, 1, 127, 2));
  SPI.general[0x53] = 7; SPI.general[0x3A] = 0x11;
  SPI.wave[0x28] = 0x38; SPI.wave[0x68] = 0x21;
  NNC6521::Status s;
  assert(chip.readStatus(s) && s.lowVoltage() && s.electrodeOff());
  assert(s.firstPoint(Channel::CH1) && s.secondPoint(Channel::CH2));
  assert(chip.clearWaveformInterrupt(Channel::CH1, true, false));
  assert(SPI.wave[0x28] == 0x28); // Preserve second flag and read-side enable bit3.
  assert(chip.clearWaveformInterrupt(Channel::CH2, true, true));
  assert(SPI.wave[0x68] == 1); // Driver id bit0 must NOT become interrupt enable.
  assert(chip.clearLowVoltageInterrupt() && SPI.general[0x53] == 6);
  SPI.frames.clear();
  assert(chip.clearLeadOffInterrupt() && SPI.general[0x3A] == 0x10);
  assert(SPI.frames[1] == std::vector<uint8_t>({0x3A, 0x80, 0x10, 0}));
  assert(SPI.frames[2] == std::vector<uint8_t>({0x3A, 0x80, 0x12, 0}));
  assert(SPI.frames[3] == std::vector<uint8_t>({0x3A, 0x80, 0x10, 0}));
  assert(SPI.general[0x33]==16 && SPI.general[0x34]==0);
  c.checkMode=2;
  assert(chip.configureLeadOff(c) && SPI.general[0x33]==0xBC && SPI.general[0x34]==0xA);
  c.lowThreshold=0x123;
  for (uint8_t mode=0;mode<3;++mode) {
    c.checkMode=mode; assert(chip.configureLeadOff(c));
    uint8_t lo=0,hi=0;
    assert(chip.readRegister(Bank::General,0x33,lo) && chip.readRegister(Bank::General,0x34,hi));
    assert((lo | (hi<<8))==(mode==1 ? 0 : 0x123));
    assert(SPI.general[0x31]==0xBC && SPI.general[0x32]==0xA);
  }
  SPI.frames.clear();
  c.lowThreshold=-2; assert(!chip.configureLeadOff(c) && SPI.frames.empty());
  c.lowThreshold=4096; assert(!chip.configureLeadOff(c) && SPI.frames.empty());
  c.lowThreshold=0;
  c.digitalThreshold = 4096; assert(!chip.configureLeadOff(c));
  assert(!chip.configureLowVoltage(true, static_cast<NNC6521::LvdThreshold>(5)));
  assert(!chip.configureWaveformInterrupt(Channel::CH1, true, 129, 1, 1));
}

static void testFailureShutdown() {
  resetMock(); NNC6521 chip(10, 9); assert(chip.begin());
  uint8_t data[] = {0, 40}; NNC6521::WaveformConfig c;
  SPI.corruptBank = 0; SPI.corruptAddress = 0x34;
  assert(!chip.configureLeadOff(NNC6521::LeadOffConfig()));
  assert(chip.lastError()==Error::ReadbackMismatch && pins[9]==LOW);
  SPI.corruptAddress=-1;
  assert(chip.begin());
  SPI.corruptBank = 0x40; SPI.corruptAddress = 0x45;
  assert(!chip.configureWaveform(Channel::CH2, data, 2, c));
  assert(chip.lastError() == Error::ReadbackMismatch && pins[9] == LOW);
  assertStopped(); assert(!chip.start(Channel::CH2));
  SPI.corruptAddress = -1;
  assert(chip.begin() && chip.configureWaveform(Channel::CH1, data, 2, c));
  SPI.corruptBank = 0; SPI.corruptAddress = 0x41;
  assert(!chip.start(Channel::CH1));
  assert(chip.lastError() == Error::ReadbackMismatch && pins[9] == LOW);
  assertStopped();
}

static void testUnityScaleAfterReconfigure() {
  resetMock(); NNC6521 chip(10,9); assert(chip.begin());
  uint8_t samples[]={196};
  for (Channel ch : {Channel::CH1,Channel::CH2}) {
    const uint8_t base=ch==Channel::CH1 ? 0 : 0x40;
    NNC6521::WaveformConfig c; c.maxCurrentMicroamps=100000;
    c.positiveShift=1; c.negativeShift=2;
    assert(chip.configureWaveform(ch,samples,1,c));
    assert(SPI.wave[base+0x24]==0x81 && SPI.wave[base+0x22]==0x82);
    c.positiveShift=c.negativeShift=0;
    assert(chip.configureWaveform(ch,samples,1,c));
    assert(SPI.wave[base+0x24]==0x80 && SPI.wave[base+0x22]==0x80);
    assert(SPI.ram[base>>6][0]==196);
    for(int repeat=0;repeat<2;++repeat) {
      assert(chip.start(ch)); assert((SPI.general[0x41+(base>>6)]&9)==9);
      assert(chip.stop(ch)); assert((SPI.general[0x41+(base>>6)]&9)==0);
      assert(SPI.wave[base+0x24]==0x80 && SPI.wave[base+0x22]==0x80);
    }
    for(uint8_t shift=0;shift<=8;++shift) {
      c.positiveShift=shift;c.negativeShift=8-shift;
      assert(chip.configureWaveform(ch,samples,1,c));
      assert(SPI.wave[base+0x24]==(0x80|shift));
      assert(SPI.wave[base+0x22]==(0x80|(8-shift)));
    }
  }
}

static void seedOtp(bool current, uint16_t dref=29000) {
  for (unsigned ch=0;ch<2;++ch) for(unsigned i=0;i<25;++i) {
    unsigned addr=(current?6:0)+ch*50+i*2;
    SPI.otp[addr]=uint8_t(dref);SPI.otp[addr+1]=uint8_t(dref>>8);
  }
}
static void testCalibratedCeiling() {
  resetMock();seedOtp(true,24485);
  NNC6521 chip(10,9);assert(chip.begin());
  uint8_t shape=255,out=0;uint16_t coefficient=0;
  NNC6521::WaveformConfig c;c.negativeEnabled=false;
  assert(chip.configureCalibratedWaveform(Channel::CH1,&shape,1,100000,c,&out,coefficient));
  assert(c.gain==NNC6521::Gain::X16 && out==255 && coefficient==24485);
  assertStopped();
  // Same physical codes are rejected by the independent nominal/raw model.
  assert(!chip.configureWaveform(Channel::CH1,&out,1,c));
  assert(chip.lastError()==Error::InvalidArgument);
  assert(!chip.configureCalibratedWaveform(Channel::CH1,&shape,1,100001,c,&out,coefficient));
  c.maxCurrentMicroamps=99999;
  assert(!chip.configureCalibratedWaveform(Channel::CH1,&shape,1,100000,c,&out,coefficient));
  c.maxCurrentMicroamps=100000;c.positiveOffset=1;
  assert(!chip.configureCalibratedWaveform(Channel::CH1,&shape,1,100000,c,&out,coefficient));
  c.positiveOffset=0;c.negativeShift=1;
  assert(!chip.configureCalibratedWaveform(Channel::CH1,&shape,1,100000,c,&out,coefficient));
  c.negativeShift=0;
  assert(chip.configureCalibratedWaveform(Channel::CH1,&shape,1,100000,c,&out,coefficient));
  assert(chip.start(Channel::CH1));
  assert(!chip.configureCalibratedWaveform(Channel::CH1,&shape,1,100000,c,&out,coefficient));
  assert(chip.lastError()==Error::Busy);assert(chip.stopAll());assertStopped();
  chip.end();resetMock();seedOtp(true,20000);
  NNC6521 unrepresentable(10,9);assert(unrepresentable.begin());
  assert(!unrepresentable.configureCalibratedWaveform(Channel::CH1,&shape,1,100000,c,&out,coefficient));
  assert(unrepresentable.lastError()==Error::InvalidArgument);assertStopped();
}
static void testVendorCalibration() {
  for (bool current : {false,true}) {
    resetMock(); seedOtp(current);
    if(current) {
      const uint8_t trim[]={0x11,0x12,9,0x41,0x21,0x22};
      for(unsigned i=0;i<6;++i)SPI.otp[0x6A+i]=trim[i];
    }
    NNC6521 chip(10,9);assert(chip.begin());assertStopped();
    const auto &info=chip.calibrationInfo();
    assert(info.valid[0] && info.valid[1]);
    assert(info.layout==(current?NNC6521::OtpLayout::Current:NNC6521::OtpLayout::Legacy));
    assert(info.trimSource==(current?NNC6521::TrimSource::OtpCopy:NNC6521::TrimSource::Defaults));
    assert(SPI.analogTrim[0]==(current?0x11:0x10));assert(SPI.general[0x1B]==0);
    uint8_t shape[]={0,64,128,255}, data[4]={};uint16_t coefficient=0;
    NNC6521::Gain gain;
    assert(chip.makeCalibratedSamples(Channel::CH2,shape,4,10000,data,gain,coefficient));
    assert(coefficient==29000 && gain==NNC6521::Gain::X2);
    assert(data[0]==0 && data[1]==43 && data[2]==86 && data[3]==172);
    const unsigned peaks[]={1000,5000,10000,20000,40000,100000};
    for(unsigned peak:peaks) {
      assert(chip.makeCalibratedSamples(Channel::CH1,shape,4,peak,data,gain,coefficient));
      assert(data[0]==0 && data[1]<=data[2] && data[2]<=data[3]);
      const unsigned multiplier=16>>(uint8_t(gain)>>4);
      double modeled=double(data[3])*multiplier*coefficient/1000.0;
      assert(modeled<=peak+29 && modeled>=double(peak)-multiplier*29);
    }
    assert(!chip.makeCalibratedSamples(Channel::CH1,shape,4,999,data,gain,coefficient));
    uint8_t zero=0;assert(!chip.makeCalibratedSamples(Channel::CH1,&zero,1,1000,data,gain,coefficient));
    NNC6521::WaveformConfig c;assert(chip.configureWaveform(Channel::CH1,&zero,1,c));
    assert(chip.start(Channel::CH1));
    assert(!chip.makeCalibratedSamples(Channel::CH1,shape,4,5000,data,gain,coefficient));
    assert(chip.lastError()==Error::Busy);chip.end();assert(!chip.calibrationInfo().valid[0]);
  }
  resetMock();seedOtp(true);SPI.unstableOtpAddress=8;
  NNC6521 unstable(10,9);assert(unstable.begin());assert(!unstable.calibrationInfo().valid[0]);
  uint8_t shape=255,data=0;uint16_t d=0;NNC6521::Gain gain;
  assert(!unstable.makeCalibratedSamples(Channel::CH1,&shape,1,1000,&data,gain,d));
  assert(unstable.lastError()==Error::CalibrationUnavailable);assertStopped();
  resetMock();SPI.general[0x12]=0x5A;SPI.general[0x13]=0x17;
  NNC6521 hardware(10,9);assert(hardware.begin());
  assert(hardware.calibrationInfo().trimSource==NNC6521::TrimSource::Hardware);
  assert(hardware.calibrationInfo().trim[0]==0x17 && !hardware.calibrationInfo().valid[0]);
  resetMock();SPI.corruptAddress=0x13;SPI.corruptBank=0;
  NNC6521 failTrim(10,9);assert(!failTrim.begin());assert(pins[9]==LOW);assertStopped();
}

static void testPreparedCurrentAndFallback() {
  using Policy=NNC6521::CurrentPolicy;using Source=NNC6521::CoefficientSource;
  resetMock();seedOtp(true,29000);NNC6521 chip(10,9);assert(chip.begin());
  NNC6521::WaveformConfig cfg;NNC6521::PreparedWaveform p;
  uint8_t shape[]={0,127,255};SPI.frames.clear();
  assert(chip.prepareCurrentWaveform(Channel::CH1,shape,3,5000,cfg,p));
  assert(SPI.frames.empty() && p.source==Source::Factory && !p.clipped);
  assert(chip.applyPreparedWaveform(p));assertStopped();assert(chip.start(Channel::CH1));assert(chip.stopAll());
  assert(chip.applyPreparedWaveform(p));assertStopped();
  SPIClass other;for(unsigned ch=0;ch<2;++ch)for(unsigned i=0;i<25;++i){unsigned a=6+50*ch+2*i;other.otp[a]=0;other.otp[a+1]=125;}
  NNC6521 second(30,31,32,other);assert(second.begin());
  assert(!second.applyPreparedWaveform(p));NNC6521::PreparedWaveform q;
  assert(second.prepareCurrentWaveform(Channel::CH1,shape,3,5000,cfg,q));assert(q.coefficientNa==32000 && p.coefficientNa==29000);
  assert(chip.begin());assert(!chip.applyPreparedWaveform(p));
  resetMock();seedOtp(true,20000);NNC6521 low(10,9);assert(low.begin());
  assert(!low.prepareCurrentWaveform(Channel::CH1,shape,3,100000,cfg,p));
  assert(low.prepareCurrentWaveform(Channel::CH1,shape,3,100000,cfg,p,Policy::FactoryOnly,true));
  assert(p.clipped && p.samples[2]==255 && p.modeledPeakNanoamps==81600000);
  assert(low.applyPreparedWaveform(p));assertStopped();
  resetMock();NNC6521 blank(10,9);assert(blank.begin());
  assert(!blank.calibrationInfo().valid[0]);assert(blank.calibrationInfo().coefficientSource[0]==Source::Defaults);
  assert(!blank.prepareCurrentWaveform(Channel::CH1,shape,3,5000,cfg,p));
  assert(blank.prepareCurrentWaveform(Channel::CH1,shape,3,5000,cfg,p,Policy::VendorCompatible));
  assert(p.coefficientNa==29000 && p.source==Source::Defaults);assert(blank.applyPreparedWaveform(p));assertStopped();
  resetMock();seedOtp(true);SPI.otp[8]=SPI.otp[9]=0;NNC6521 hole(10,9);assert(hole.begin());
  assert(!hole.calibrationInfo().valid[0]);assert(hole.calibrationInfo().coefficientSource[0]==Source::Repaired);
  assert(hole.calibrationInfo().repairedPoints[0]==1);
  assert(hole.prepareCurrentWaveform(Channel::CH1,shape,3,5000,cfg,p,Policy::VendorCompatible));assert(p.coefficientNa==29000);
  resetMock();seedOtp(true);SPI.unstableOtpAddress=8;NNC6521 unstable(10,9);assert(unstable.begin());
  assert(unstable.calibrationInfo().coefficientSource[0]==Source::Defaults);
  assertStopped();
}
int main() {
  testPreparedCurrentAndFallback();
  testCalibratedCeiling();
  testVendorCalibration();
  resetMock();
  {
    seedOtp(false,0x5A5A);
    NNC6521 otp(10,9); uint16_t value=0;
    assert(!otp.readCalibrationPoint(Channel::CH1,0,value));
    assert(otp.begin());SPI.frames.clear();
    assert(otp.readCalibrationPoint(Channel::CH2,24,value) && value==0x5A5A);
    assert(SPI.frames[0]==std::vector<uint8_t>({0x1D,0x80,98,0}));
    assert(SPI.frames[1]==std::vector<uint8_t>({0x1B,0x80,0x54,0}));
    assert(SPI.frames[3]==std::vector<uint8_t>({0x1B,0x80,0x50,0}));
    assert(SPI.general[0x1D]==99 && SPI.general[0x1B]==0x50);
    assert(!otp.readCalibrationPoint(Channel::CH1,25,value));
    uint8_t sample=0;NNC6521::WaveformConfig c;
    assert(otp.configureWaveform(Channel::CH1,&sample,1,c));assert(otp.start(Channel::CH1));
    size_t before=SPI.frames.size();assert(!otp.readCalibrationPoint(Channel::CH1,0,value));
    assert(SPI.frames.size()==before);otp.end();
  }
  testUnityScaleAfterReconfigure();
  resetMock();
  NNC6521 extendedPins(300, 301, 302);
  assert(extendedPins.begin());
  assert(pins[300] == HIGH && pins[301] == HIGH && pins[302] == HIGH);
  extendedPins.end(); assert(pins[301] == LOW);
  testTransportAndBegin();
  testWaveformAndLifecycle();
  testBoundariesAndModes();
  testDetectionAndInterrupts();
  testFailureShutdown();
  std::puts("PASS: 5 suites (transport, lifecycle, boundaries/modes, interrupts, failure shutdown)");
}
