#include <Arduino.h>
#include <SPI.h>
BridgeSerial Serial;
SPIClass SPI;
static uint32_t clockHz = 60000000;

// GPIO encoding: PA0..PA31 = 0..31, PB0..PB31 = 32..63.
void pinMode(uint32_t pin, uint8_t mode) {
  if (pin >= 64) return;
  GPIOModeTypeDef config = mode == OUTPUT ? GPIO_ModeOut_PP_5mA : GPIO_ModeIN_Floating;
  if (pin < 32) GPIOA_ModeCfg(1UL << pin, config);
  else GPIOB_ModeCfg(1UL << (pin-32), config);
}
void digitalWrite(uint32_t pin, uint8_t value) {
  if (pin >= 64) return;
  uint32_t mask = 1UL << (pin & 31);
  if (pin < 32) { if (value) GPIOA_SetBits(mask); else GPIOA_ResetBits(mask); }
  else { if (value) GPIOB_SetBits(mask); else GPIOB_ResetBits(mask); }
}
int digitalRead(uint32_t pin) {
  if (pin >= 64) return 0;
  uint32_t mask = 1UL << (pin & 31);
  return (pin < 32 ? GPIOA_ReadPortPin(mask) : GPIOB_ReadPortPin(mask)) != 0;
}
static uint64_t counter() {
  // Coherent read of a 64-bit peripheral on a 32-bit RISC-V CPU.
  static_assert(offsetof(SysTick_Type, CNT) % 4 == 0, "Counter must be word aligned");
  volatile uint32_t *words = reinterpret_cast<volatile uint32_t *>(
      reinterpret_cast<uintptr_t>(SysTick) + offsetof(SysTick_Type, CNT));
  uint32_t hi, lo, again;
  do { hi=words[1]; lo=words[0]; again=words[1]; } while (hi != again);
  return (uint64_t(hi) << 32) | lo;
}
void initializeBridgeClock() {
  SetSysClock(CLK_SOURCE_PLL_60MHz); clockHz=GetSysClock();
  SysTick->CTLR=0; SysTick->CNT=0; SysTick->CMP=~uint64_t(0);
#if defined(CH57X)
  SysTick->CTLR=SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;
#else
  SysTick->CTLR=SysTick_CTLR_STCLK | SysTick_CTLR_STE;
#endif
}
unsigned long millis() { return static_cast<uint32_t>(counter() / (clockHz / 1000)); }
void delayMicroseconds(unsigned int us) {
  uint64_t start=counter(), ticks=uint64_t(us)*(clockHz/1000000);
  while (counter()-start < ticks) {}
}
void delay(unsigned long ms) { while (ms--) delayMicroseconds(1000); }
void BridgeSerial::begin(uint32_t baud) {
  GPIOA_SetBits(GPIO_Pin_9);
  GPIOA_ModeCfg(GPIO_Pin_8, GPIO_ModeIN_PU);
  GPIOA_ModeCfg(GPIO_Pin_9, GPIO_ModeOut_PP_5mA);
  UART1_DefInit(); UART1_BaudRateCfg(baud);
}
int BridgeSerial::available() { return R8_UART1_RFC; }
int BridgeSerial::read() { return available() ? R8_UART1_RBR : -1; }
void BridgeSerial::print(char c) {
  // UART hardware drains independently of the PC receiver.
  while (R8_UART1_TFC >= UART_FIFO_SIZE) {}
  R8_UART1_THR=uint8_t(c);
}
void BridgeSerial::print(const char *s) { while (*s) print(*s++); }
void BridgeSerial::print(unsigned long value) {
  char data[11]; uint8_t count=0;
  do { data[count++]=char('0'+value%10); value/=10; } while (value);
  while (count) print(data[--count]);
}
