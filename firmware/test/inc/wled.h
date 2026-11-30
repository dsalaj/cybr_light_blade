// Minimal stand-ins for the WLED API used by blade_show.cpp (host-side test only)
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <vector>
#define PI 3.14159265358979f
#define PROGMEM
using std::min; using std::max;
template<class T, class L, class H> T constrain(T x, L lo, H hi) { return x < lo ? lo : x > hi ? hi : x; }
inline uint32_t esp_random() { static uint32_t s = 12345; s = s * 1664525u + 1013904223u; return s; }
#define RGBW32(r,g,b,w) ((uint32_t(w)<<24)|(uint32_t(r)<<16)|(uint32_t(g)<<8)|uint32_t(b))
#define BLACK 0u
struct FakeSeg {
  uint8_t speed = 128, intensity = 140, custom1 = 0; uint32_t call = 0; uint8_t* data = nullptr;
  std::vector<uint32_t> px;
  bool allocateData(size_t l) { if (!data) data = (uint8_t*)calloc(l, 1); return true; }
  void setPixelColor(int i, uint32_t c) { if (i < (int)px.size()) px[i] = c; }
  void fill(uint32_t c) { for (auto& p : px) p = c; }
};
struct FakeStrip { unsigned long now = 0; typedef void (*mode_ptr)(); uint8_t addEffect(uint8_t, mode_ptr, const char*) { return 0; } };
extern FakeSeg seg; extern FakeStrip strip;
#define SEGMENT seg
#define SEGENV seg
#define SEGLEN seg.px.size()
struct Usermod { virtual void setup() {} virtual void loop() {} virtual ~Usermod() {} };
#define REGISTER_USERMOD(x)
