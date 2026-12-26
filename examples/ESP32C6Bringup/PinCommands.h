#pragma once
#include <new>

void pinInfo(uint32_t id, bool changed=false) {
  CONTROL_SERIAL.printf("{\"id\":%lu,\"ok\":true,\"pin_config_version\":1,\"changed\":%s,\"pins\":{\"cs\":%lu,\"intb\":%lu,\"reset\":%lu,\"en\":%lu,\"mosi\":%lu,\"sclk\":%lu,\"miso\":%lu,\"boost\":%lu},\"boost_enabled\":%s,\"boost_level\":%d,\"initialized\":%d,\"raw\":%d,\"running1\":%d,\"running2\":%d}\n",
    (unsigned long)id,changed?"true":"false",(unsigned long)CS_PIN,(unsigned long)INTB_PIN,
    (unsigned long)RESET_PIN,(unsigned long)ENABLE_PIN,(unsigned long)MOSI_PIN,(unsigned long)SCLK_PIN,
    (unsigned long)MISO_PIN,(unsigned long)BOOST_PIN,boostEnabled?"true":"false",
    BOOST_PIN==255?-1:digitalRead(BOOST_PIN),initialized,rawMode,
    chip.isRunning(NNC6521::Channel::CH1),chip.isRunning(NNC6521::Channel::CH2));
}
bool pinCommand(uint32_t id,const char *cmd,const uint32_t *a,uint8_t n) {
  if(!strcmp(cmd,"PININFO") && n==0){pinInfo(id);return true;}
  if(!strcmp(cmd,"PINSET")) {
    if(n!=8){reply(id,false,"PINSET requires cs intb reset en mosi sclk miso boost; 255 disables boost");return true;}
    // Validate the whole request before touching any pin or chip state.
    for(uint8_t i=0;i<8;++i) {
      if(i==7 && a[i]==255)continue;
      if(!controlPinAllowed(a[i])){reply(id,false,"GPIO reserved or outside supported board range");return true;}
      for(uint8_t j=0;j<i;++j)if(a[i]==a[j]){reply(id,false,"GPIO assignments must be unique");return true;}
    }
    if(active || rawMode){reply(id,false,"Stop output and end expert session before changing pins");return true;}
    uint32_t *fields[]={&CS_PIN,&INTB_PIN,&RESET_PIN,&ENABLE_PIN,&MOSI_PIN,&SCLK_PIN,&MISO_PIN,&BOOST_PIN};
    bool changed=false;for(uint8_t i=0;i<8;++i)changed|=*fields[i]!=a[i];
    if(!changed){pinInfo(id);return true;}
    setBoostOutput(false);chip.end();
    digitalWrite(ENABLE_PIN,LOW);digitalWrite(RESET_PIN,LOW);
    detachInterrupt(digitalPinToInterrupt(INTB_PIN));releaseControlSPI();
    // Keep an abandoned BOOST output low; do not leave its enable line floating.
    // A pin assigned a new role below will be configured by that role instead.
    for(uint8_t i=0;i<7;++i)pinMode(*fields[i],INPUT);
    for(uint8_t i=0;i<8;++i)*fields[i]=a[i];
    chip.~NNC6521();new (&chip) NNC6521(CS_PIN,ENABLE_PIN,RESET_PIN,CONTROL_SPI);
    initialized=active=rawMode=outputArmed=rawOutputAllowed=false;resetStaging();
    noInterrupts();irqRises=irqFalls=irqLastMicros=0;interrupts();
    digitalWrite(ENABLE_PIN,LOW);pinMode(ENABLE_PIN,OUTPUT);
    digitalWrite(CS_PIN,HIGH);pinMode(CS_PIN,OUTPUT);setupManualPins();setBoostOutput(false);
    heartbeatAt=millis();heartbeatLost=false;pinInfo(id,true);return true;
  }
  if(!strcmp(cmd,"BOOST")) {
    if(n!=1 || a[0]>1){reply(id,false,"BOOST requires 0 or 1");return true;}
    if(BOOST_PIN==255){reply(id,false,"Select and apply a BOOST pin first");return true;}
    if(rawMode){reply(id,false,"End expert session first");return true;}
    if(a[0] && active){reply(id,false,"Stop output before enabling boost");return true;}
    if(!a[0] && active) {
      if(!chip.stopAll()){setBoostOutput(false);shutdown("stop_failed");reply(id,false,"Output stop failed");return true;}
      active=outputArmed=continuousDc=false;
      CONTROL_SERIAL.println(F("{\"id\":0,\"event\":\"stopped\",\"reason\":\"boost_off\",\"running1\":0,\"running2\":0}"));
    }
    setBoostOutput(a[0]!=0);heartbeatAt=millis();heartbeatLost=false;pinInfo(id);return true;
  }
  return false;
}
