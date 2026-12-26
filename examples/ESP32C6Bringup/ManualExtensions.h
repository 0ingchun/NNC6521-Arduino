#pragma once
// Manual register sessions invalidate managed configuration and are time bounded.
volatile uint32_t irqRises=0,irqFalls=0,irqLastMicros=0;
void ARDUINO_ISR_ATTR onIntbChange(){if(digitalRead(INTB_PIN))++irqRises;else ++irqFalls;irqLastMicros=micros();}
void setupManualPins(){
  digitalWrite(RESET_PIN,LOW);pinMode(RESET_PIN,OUTPUT);pinMode(INTB_PIN,INPUT);
  attachInterrupt(digitalPinToInterrupt(INTB_PIN),onIntbChange,CHANGE);
}
bool rawSafeWrite(uint32_t bank,uint32_t address,uint32_t value){
  if(rawOutputAllowed)return true;
  if(bank==0 && address==3 && (value&1))return false;
  if(bank==0 && (address==0x41 || address==0x42) && (value&8))return false;
  if(bank==1 && (address==1 || address==0x41) && (value&1))return false;
  return true;
}
bool manualCommand(uint32_t id,const char *cmd,const uint32_t *a,uint8_t n){
  if(!strcmp(cmd,"OTP") && n==2 && channelOK(a[0]) && a[1]<25){
    if(!idle(id))return true;
    uint16_t value=0;
    if(!chip.readCalibrationPoint(channel(a[0]),uint8_t(a[1]),value)){libraryReply(id,false);return true;}
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"channel\":%lu,\"index\":%lu,\"value\":%u}\n",(unsigned long)id,(unsigned long)a[0],(unsigned long)a[1],unsigned(value));return true;
  }
  if(!strcmp(cmd,"INFO") && n==0){
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"firmware\":\"NNC6521-C6-Manual-1.9\",\"spi_hz\":%lu,\"cs\":%lu,\"intb\":%lu,\"reset\":%lu,\"en\":%lu,\"mosi\":%lu,\"sclk\":%lu,\"miso\":%lu,\"boost\":%lu,\"boost_enabled\":%s,\"initialized\":%d,\"raw\":%d,\"armed\":%d,\"en_level\":%d,\"reset_level\":%d}\n",
      (unsigned long)id,(unsigned long)configuredSpiHz,(unsigned long)CS_PIN,(unsigned long)INTB_PIN,
      (unsigned long)RESET_PIN,(unsigned long)ENABLE_PIN,(unsigned long)MOSI_PIN,(unsigned long)SCLK_PIN,
      (unsigned long)MISO_PIN,(unsigned long)BOOST_PIN,boostEnabled?"true":"false",initialized,rawMode,outputArmed,
      digitalRead(ENABLE_PIN),digitalRead(RESET_PIN));return true;
  }
  if(!strcmp(cmd,"IRQ") && n==1 && a[0]<=1){
    noInterrupts();uint32_t rises=irqRises,falls=irqFalls,last=irqLastMicros;
    if(a[0])irqRises=irqFalls=irqLastMicros=0;interrupts();
    CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"intb_level\":%d,\"rises\":%lu,\"falls\":%lu,\"last_edge_us\":%lu}\n",(unsigned long)id,digitalRead(INTB_PIN),(unsigned long)rises,(unsigned long)falls,(unsigned long)last);return true;
  }
  if(!strcmp(cmd,"ARM") && n==1 && a[0]<=1){
    if(!a[0]){shutdown("output_disarmed");reply(id,true);return true;}
    if(!idle(id))return true;outputArmed=true;reply(id,true);return true;
  }
  if(!strcmp(cmd,"RESET") && n==0){
    shutdown("hardware_reset");digitalWrite(RESET_PIN,LOW);delay(5);digitalWrite(RESET_PIN,HIGH);resetStaging();reply(id,true);return true;
  }
  if(!strcmp(cmd,"RAWARM") && (n==0 || n==2)){
    uint32_t duration=n?a[0]:2000,allow=n?a[1]:0;
    if(duration<100 || duration>30000 || allow>1){reply(id,false,"Raw duration 100..30000 ms, output flag 0/1");return true;}
    if(!idle(id))return true;
    if(allow && !outputArmed){reply(id,false,"Output locked: ARM required");return true;}
    if(!chip.stopAll()){libraryReply(id,false);return true;}
    rawMode=true;rawOutputAllowed=allow;applied[0]=applied[1]=false;
    heartbeatAt=startedAt=millis();durationMs=duration;reply(id,true);return true;
  }
  if((!strcmp(cmd,"WRITE") && n==3) || (!strcmp(cmd,"MASK") && n==4)){
    if(!rawMode){reply(id,false,"Open a RAWARM session first");return true;}
    if(a[0]>1 || a[1]>255 || a[2]>255 || (n==4 && a[3]>255)){reply(id,false,"Register byte range");return true;}
    NNC6521::Bank bank=a[0]?NNC6521::Bank::Waveform:NNC6521::Bank::General;
    uint8_t v=uint8_t(a[2]);
    if(n==4){uint8_t old=0;if(!chip.readRegister(bank,uint8_t(a[1]),old)){libraryReply(id,false);return true;}
      if(a[0]==1 && (a[1]==0x28 || a[1]==0x68))old=(old>>3)&1;
      if(a[0]==0 && a[1]==0x3A)old&=~uint8_t(2);
      v=(old&~uint8_t(a[2]))|(uint8_t(a[3])&uint8_t(a[2]));}
    if(!rawSafeWrite(a[0],a[1],v)){reply(id,false,"Raw output locked: enable bits denied");return true;}
    libraryReply(id,chip.writeRegisterUnsafe(bank,uint8_t(a[1]),v));return true;
  }
  return false;
}

