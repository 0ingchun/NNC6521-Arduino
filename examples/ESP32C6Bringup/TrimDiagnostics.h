#pragma once
// Bench-only build: -DNNC6521_TRIM_DIAGNOSTIC. No OTP program command exists.
// Raw SPI access is deliberately limited to reads and volatile oscillator trim.
bool trimDiagPreloadReady=false;
uint8_t trimDiagRead(uint8_t address) {
  CONTROL_SPI.beginTransaction(SPISettings(configuredSpiHz, MSBFIRST, SPI_MODE0));
  digitalWrite(CS_PIN, LOW); delayMicroseconds(1);
  CONTROL_SPI.transfer(address); CONTROL_SPI.transfer(0);
  uint8_t value=CONTROL_SPI.transfer(0);
  delayMicroseconds(1);digitalWrite(CS_PIN,HIGH);delayMicroseconds(1);CONTROL_SPI.endTransaction();
  return value;
}
void trimDiagWrite(uint8_t address,uint8_t value) {
  CONTROL_SPI.beginTransaction(SPISettings(configuredSpiHz,MSBFIRST,SPI_MODE0));
  digitalWrite(CS_PIN,LOW);delayMicroseconds(1);
  CONTROL_SPI.transfer(address);CONTROL_SPI.transfer(0x80);CONTROL_SPI.transfer(value);CONTROL_SPI.transfer(0);
  delayMicroseconds(1);digitalWrite(CS_PIN,HIGH);delayMicroseconds(1);CONTROL_SPI.endTransaction();
}
void trimDiagState(uint32_t id) {
  CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"diagnostic\":true,\"tag\":%u,\"trim_registers\":[",(unsigned long)id,trimDiagRead(0x12));
  for(uint8_t i=0;i<6;++i){if(i)CONTROL_SERIAL.print(',');CONTROL_SERIAL.print(trimDiagRead(0x13+i));}
  CONTROL_SERIAL.printf("],\"unlock\":%u,\"clock\":%u,\"hsi_power\":%u,\"initialized\":%u}\n",trimDiagRead(0x1B),trimDiagRead(2),trimDiagRead(0x40),initialized);
}
bool trimDiagnosticCommand(uint32_t id,const char *cmd,const uint32_t *a,uint8_t n) {
  // Read/trim builds cannot arm stimulation. A separate, explicit bench build
  // permits only CH1 managed waveform runs <=1s for pre/post-output OTP reads.
  if(!strcmp(cmd,"RAWARM") || !strcmp(cmd,"DCSTART") || !strcmp(cmd,"BOOST")){
    reply(id,false,"Stimulation/BOOST forbidden in trim diagnostic build");return true;
  }
#ifndef NNC6521_TRIM_WAVE_BENCH
  if(!strcmp(cmd,"ARM") || !strcmp(cmd,"START")){
    reply(id,false,"Stimulation forbidden in read/trim diagnostic build");return true;
  }
#else
  if(!strcmp(cmd,"START") && (n!=2 || a[0]!=1 || a[1]>1000)){
    reply(id,false,"OTP waveform bench permits CH1 only, at most 1000 ms");return true;
  }
#endif
  if(!strcmp(cmd,"FIRSTTRIM")){
    // Fresh MCU boot holds EN/RESET low. Release them once, without begin(),
    // OTP access, or any trim-data write before taking the first snapshot.
    // A host must separately document whether board power was truly removed.
    if(n || initialized || active || rawMode || configuredSpiHz ||
       digitalRead(ENABLE_PIN)!=LOW || digitalRead(RESET_PIN)!=LOW){
      reply(id,false,"FIRSTTRIM requires fresh boot, EN/RESET low, no prior SPI/init");return true;
    }
    if(!prepareControlSPI(1000000)){reply(id,false,"Diagnostic SPI setup failed");return true;}
    digitalWrite(ENABLE_PIN,HIGH);delay(5);digitalWrite(RESET_PIN,HIGH);delay(20);
    trimDiagPreloadReady=true;trimDiagState(id);return true;
  }
  if(strcmp(cmd,"TRIMINFO") && strcmp(cmd,"OTPDUMP") && strcmp(cmd,"OSCTRIM") && strcmp(cmd,"PRETRIM"))return false;
  if(!strcmp(cmd,"PRETRIM") && n==0){
    if(active || rawMode || !configuredSpiHz){reply(id,false,"Idle configured SPI required");return true;}
    chip.end();initialized=false;outputArmed=false;resetStaging();
    digitalWrite(RESET_PIN,LOW);digitalWrite(ENABLE_PIN,HIGH);delay(5);digitalWrite(RESET_PIN,HIGH);delay(20);
    trimDiagState(id);return true;
  }
  bool preloadRead=trimDiagPreloadReady && !initialized && !active && !rawMode &&
                   (!strcmp(cmd,"TRIMINFO") || !strcmp(cmd,"OTPDUMP"));
  if(!preloadRead && !idle(id))return true;
  if(!strcmp(cmd,"TRIMINFO") && n==0){trimDiagState(id);return true;}
  if(!strcmp(cmd,"OTPDUMP") && n==3 && a[0]<128 && a[1]>=1 && a[1]<=16 && a[0]+a[1]<=128 && (a[2]==100 || a[2]==1000)){
    uint8_t data[16][3];
    for(uint8_t i=0;i<a[1];++i)for(uint8_t k=0;k<3;++k){
      trimDiagWrite(0x1D,uint8_t((a[0]+i+0x70)&0x7F));
      trimDiagWrite(0x1B,0x54);delayMicroseconds(a[2]);data[i][k]=trimDiagRead(0x1E);trimDiagWrite(0x1B,0x50);
    }
    trimDiagWrite(0x1B,0); // Exit OTP read mode, never programming mode.
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"physical_start\":%lu,\"wait_us\":%lu,\"triples\":[",(unsigned long)id,(unsigned long)a[0],(unsigned long)a[2]);
    for(uint8_t i=0;i<a[1];++i){if(i)CONTROL_SERIAL.print(',');CONTROL_SERIAL.printf("[%u,%u,%u]",data[i][0],data[i][1],data[i][2]);}
    CONTROL_SERIAL.println("]}");return true;
  }
  if(!strcmp(cmd,"OSCTRIM") && n==2 && a[0]<128 && a[1]<=1){
    // Register 0x16 only: six analog data registers are copied on 0xAA,
    // but all other data registers retain their initialized values.
    trimDiagWrite(0x1B,0);trimDiagWrite(0x16,uint8_t(a[0]));
    if(a[1]){trimDiagWrite(0x1B,0xAA);trimDiagWrite(0x1B,0);}
    trimDiagState(id);return true;
  }
  reply(id,false,"Invalid trim diagnostic arguments");return true;
}
