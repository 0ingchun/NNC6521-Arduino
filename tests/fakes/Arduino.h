#pragma once
#include <stdint.h>
#include <stddef.h>
#ifdef NNC6521_TEST_CONSOLE
#include <string>
#include <cstdarg>
#include <cstdio>
#define F(s) (s)
class TestSerial {
public:
  std::string input, output;
  void begin(unsigned long) {}
  size_t setRxBufferSize(size_t size) { return size; }
  int available() { return static_cast<int>(input.size()); }
  int read() { if (input.empty()) return -1; int c=static_cast<unsigned char>(input[0]); input.erase(0,1); return c; }
  void print(const char *s) { output += s; }
  void print(char c) { output += c; }
  void printf(const char *format, ...) { char buf[1024]; va_list args; va_start(args,format); vsnprintf(buf,sizeof(buf),format,args);va_end(args);output+=buf; }
  template<class T> void print(T value) { output += std::to_string(value); }
  template<class T> void println(T value) { print(value); output += '\n'; }
};
extern TestSerial Serial;
unsigned long millis();
#endif
static const uint8_t LOW = 0, HIGH = 1, INPUT = 0, OUTPUT = 1;
void pinMode(uint32_t pin, uint8_t mode);
void digitalWrite(uint32_t pin, uint8_t level);
int digitalRead(uint32_t pin);
void delay(unsigned long ms);
void delayMicroseconds(unsigned int us);
