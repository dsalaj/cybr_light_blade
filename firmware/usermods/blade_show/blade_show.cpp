// Blade Show: the Light Blade chain show (tools/chain_show.py) as a native WLED effect.
//
// Each blade is 10 WS2811 pixels driving 12 white 0805 LEDs (pixels 1-4, one LED per
// R/G/B channel) and 6 filaments (pixels 5-10, all three channels tied together).
// The effect animates all 18 light sources per blade by their real position on the
// PCB and packs them back into 10 pixels, exactly like the Python script.
//
// Blades in the chain = segment length / 10.
// Sliders: Speed (128 = real time), Filaments (filament level, 140 = 0.55 like the
// script), Scene (0 = full show, 1-10 = loop one scene).
// Turn WLED's colour gamma correction off (LED settings, or cfg light.gc.col = 1.0):
// the effect applies its own gamma 2.2, as the script did for streamed frames.

#include "wled.h"

namespace {

constexpr int NS = 18;        // light sources per blade
constexpr int MAXB = 12;      // blades supported (120 pixels)
constexpr int MAXK = MAXB * NS;
constexpr float GAMMA = 2.2f;
constexpr float X0 = 85.0f, X1 = 330.0f;  // hilt end ... tip end (mm)

enum Group : uint8_t { RACK, RAILS, HILT, ROW, LEAD, TIP };

struct Source { uint8_t px; int8_t ch; float x; Group grp; uint8_t order; };

// ref           px ch   x      group order   (ch -1 = filament)
const Source SRC[NS] = {
  {0, 0,  91.5f, HILT, 0},   // D1
  {0, 1, 100.8f, HILT, 1},   // D2
  {0, 2, 110.2f, HILT, 2},   // D3
  {1, 0, 119.5f, ROW, 0},    // D4
  {1, 1, 128.8f, ROW, 1},    // D5
  {1, 2, 138.2f, ROW, 2},    // D6
  {2, 0, 261.0f, TIP, 0},    // D7
  {2, 1, 324.0f, TIP, 1},    // D8
  {2, 2, 324.0f, TIP, 2},    // D9
  {3, 0, 165.0f, LEAD, 0},   // D10
  {3, 1, 169.0f, LEAD, 1},   // D17
  {3, 2, 173.25f, LEAD, 2},  // D18
  {4, -1, 119.0f, RAILS, 0}, // D11
  {5, -1, 177.0f, RACK, 0},  // D12
  {6, -1, 192.5f, RACK, 1},  // D13
  {7, -1, 207.7f, RACK, 2},  // D14
  {8, -1, 233.0f, RACK, 3},  // D15
  {9, -1, 285.5f, RAILS, 1}, // D16
};
constexpr int S_D1 = 0, S_D8 = 7, S_D9 = 8, S_RACK2 = 15;
constexpr int S_RACK0 = 13, S_LEAD0 = 9;

inline bool isFil(int s) { return SRC[s].ch < 0; }
inline float srcU(int s) { return (SRC[s].x - X0) / (X1 - X0); }  // 0 hilt .. 1 tip

// ---------------------------------------------------------------- helpers

inline float clampf(float x, float lo = 0.f, float hi = 1.f) { return x < lo ? lo : x > hi ? hi : x; }
inline float easef(float x) { x = clampf(x); return x * x * (3.f - 2.f * x); }
inline float gaussf(float d, float w) { float q = d / w; return expf(-q * q); }
inline float pymod(float x, float m) { return x - m * floorf(x / m); }  // Python %, always >= 0
inline float tri(float x) { return 1.f - fabsf(pymod(x, 2.f) - 1.f); }
inline float soft(float x) { return powf(0.5f - 0.5f * cosf(2.f * PI * x), 1.5f); }
inline float humLed(float t, float u) { return 0.15f + 0.05f * soft(t / 3.f - u); }
inline float humFil(float t, float u) { return 0.40f + 0.10f * soft(t / 3.f - u); }

struct Rng {  // xorshift32, seeded fresh for every scene
  uint32_t s;
  float rnd() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return (s >> 8) * (1.f / 16777216.f); }
  float uniform(float a, float b) { return a + (b - a) * rnd(); }
  int below(int n) { int v = int(rnd() * n); return v < n ? v : n - 1; }
};

// ---------------------------------------------------------------- scenes

enum SceneId : uint8_t { BREATH, CONSTELLATION, CASCADE, CHARGE, OVERLOAD, SCANNER, NEON, TIDE, POWERDOWN, DARK, NSCENES };

struct SceneDef { float dur, xfade, relFil, relLed, attack; };
// attack 0 = rise instantly (accents); > 0 = rise softly (calm scenes)
const SceneDef SCENES[NSCENES] = {
  {9.0f, 1.5f, 0.4f, 0.4f, 0.2f},    // breath
  {8.0f, 1.5f, 0.5f, 0.5f, 0.0f},    // constellation
  {7.0f, 1.0f, 0.6f, 0.25f, 0.0f},   // cascade
  {7.5f, 0.8f, 0.3f, 0.25f, 0.06f},  // charge
  {2.2f, 0.3f, 0.0f, 0.0f, 0.0f},    // overload
  {8.0f, 0.0f, 0.8f, 0.5f, 0.12f},   // scanner
  {8.0f, 0.5f, 0.0f, 0.1f, 0.0f},    // neon
  {8.0f, 1.5f, 0.4f, 0.4f, 0.2f},    // tide
  {4.5f, 1.0f, 0.3f, 0.25f, 0.06f},  // power-down
  {1.5f, 0.8f, 0.3f, 0.3f, 0.0f},    // dark
};

constexpr int MAXG = 8;  // constellation glints per scene
const float NEON_TOGGLES[] = {0.0f, 0.05f, 0.13f, 0.17f, 0.33f, 0.36f, 0.55f};  // odd count: ends on

struct ShowState {
  uint8_t n;               // blades
  uint8_t scene;
  uint8_t sel;             // scene slider value the show was started with
  uint32_t sceneStart;     // ms
  float last;              // scene time of the previous frame (s)
  // planned random events for the current scene
  float wavePeriod[MAXB][4], wavePhase[MAXB][4];   // constellation, per blade x (hilt,row,lead,tip)
  float glintT[MAXG]; uint16_t glintK[MAXG]; uint8_t nGlints;
  float neonStart[MAXB][6]; float neonFirst[MAXB];  // per blade, filament source 12..17
  float glitchT[2]; uint8_t glitchB[2]; bool glitchDrop[2];
  float shown[MAXK], state[MAXK], frozen[MAXK], target[MAXK];
};

int ledGroupIdx(Group g) { return g == HILT ? 0 : g == ROW ? 1 : g == LEAD ? 2 : 3; }

void planScene(ShowState& S) {
  Rng r{esp_random() | 1u};
  const int n = S.n;
  const float d = SCENES[S.scene].dur;
  if (S.scene == CONSTELLATION) {
    for (int b = 0; b < n; b++)
      for (int g = 0; g < 4; g++) { S.wavePeriod[b][g] = r.uniform(4.f, 7.f); S.wavePhase[b][g] = r.rnd(); }
    S.nGlints = 0;
    float t = r.uniform(0.8f, 2.0f);
    while (t < d - 0.8f && S.nGlints < MAXG) {
      S.glintT[S.nGlints] = t;
      S.glintK[S.nGlints] = r.below(n) * NS + r.below(12);  // any 0805 in the chain
      S.nGlints++;
      t += r.uniform(1.2f, 2.6f);
    }
  } else if (S.scene == NEON) {
    float settle = 0.f;
    for (int b = 0; b < n; b++) {
      S.neonFirst[b] = 1e9f;
      for (int i = 0; i < 6; i++) {
        const Source& src = SRC[12 + i];
        int seq = src.grp == RACK ? src.order : 4 + src.order;
        float st = 0.4f + b * 0.7f + seq * 0.08f + r.uniform(0.f, 0.05f);
        S.neonStart[b][i] = st;
        if (st < S.neonFirst[b]) S.neonFirst[b] = st;
        if (st > settle) settle = st;
      }
    }
    settle += 0.8f;
    for (int j = 0; j < 2; j++) {
      S.glitchT[j] = r.uniform(settle, d - 0.6f);
      S.glitchB[j] = r.below(n);
      S.glitchDrop[j] = r.rnd() < 0.5f;
    }
  }
}

// target levels for scene time t (s)
void sceneLevels(ShowState& S, float t) {
  const int n = S.n, K = n * NS;
  const float d = SCENES[S.scene].dur;
  float* out = S.target;

  switch (S.scene) {
    case BREATH: {
      const float period = 5.f;
      for (int k = 0; k < K; k++) {
        int b = k / NS, s = k % NS;
        if (!isFil(s)) { out[k] = 0.f; continue; }
        float phase = SRC[s].grp == RACK ? t / period - 0.10f * SRC[s].order - 0.22f * b
                                         : t / period + 0.5f - 0.22f * b;  // rails breathe against the rack
        out[k] = 0.05f + 0.55f * soft(phase);
      }
    } break;

    case CONSTELLATION: {
      for (int k = 0; k < K; k++) {
        int b = k / NS, s = k % NS;
        if (isFil(s)) { out[k] = 0.03f; continue; }  // just enough to show the shapes
        int g = ledGroupIdx(SRC[s].grp);
        // the trio rolls: each LED trails the one before it a little
        out[k] = 0.04f + 0.45f * soft(t / S.wavePeriod[b][g] + S.wavePhase[b][g] - 0.06f * SRC[s].order);
      }
      for (int i = 0; i < S.nGlints; i++)
        if (t - S.glintT[i] >= 0.f && t - S.glintT[i] < 0.05f) out[S.glintK[i]] = 1.f;
    } break;

    case CASCADE: {
      const float step = 0.28f;
      const int bars = 4 * n, loop = bars + 3;  // short gap before the next pass
      for (int k = 0; k < K; k++) out[k] = SRC[k % NS].grp == RAILS ? 0.10f : 0.f;
      int i = int(t / step) % loop;
      float since = pymod(t, step);
      if (i < bars && since < 0.06f) {
        int b = i / 4, order = i % 4;
        out[b * NS + S_RACK0 + order] = 1.f;
        if (order == 0)  // entering a new blade: tick its lead-in trio
          for (int j = 0; j < 3; j++) out[b * NS + S_LEAD0 + j] = 0.8f;
      }
    } break;

    case CHARGE: {
      const float run = 3.2f;
      const float lag = (d - run - 1.5f) / max(1, n - 1);
      for (int k = 0; k < K; k++) {
        int b = k / NS, s = k % NS;
        float u = srcU(s), tl = t - b * lag, lv;
        if (tl < 0.f) lv = 0.f;
        else if (tl < run) {
          float front = easef(tl / run) * 1.08f;
          if (isFil(s)) lv = 0.5f * easef((front - u) / 0.15f);  // fill in as the front passes
          else {
            lv = u < front ? 0.12f : 0.f;
            lv += gaussf(u - front, 0.07f);                        // bright leading point
            float pos = pymod(tl / 0.8f, 1.f) * front;             // one soft packet riding up
            lv += 0.6f * gaussf(u - pos, 0.08f);
          }
        } else {
          lv = isFil(s) ? humFil(t, u) : humLed(t, u);
          if (SRC[s].grp == RACK && tl - run < 0.1f) lv = 1.f;   // clack
        }
        out[k] = lv;
      }
    } break;

    case OVERLOAD: {
      const float build = d - 0.75f;
      if (t < build) {
        float ph = 2.f * t + 6.f * t * t / build;
        float lv = 0.3f + 0.7f * (0.5f + 0.5f * sinf(2.f * PI * ph));
        for (int k = 0; k < K; k++) out[k] = lv * (isFil(k % NS) ? 1.5f : 1.f);
      } else {
        int q = int((t - build) / 0.07f);
        bool on = q < 6 && q % 2 == 0;
        for (int k = 0; k < K; k++) out[k] = on ? (isFil(k % NS) ? 1.6f : 1.f) : 0.f;
      }
    } break;

    case SCANNER: {
      const float w = 0.12f / n;
      float head = easef(tri(2.f * t / d));
      bool atEnd = fabsf(t - d / 2.f) < 0.12f;
      for (int k = 0; k < K; k++) {
        int b = k / NS, s = k % NS;
        float dg = (b + srcU(s)) / n - head;
        float lv;
        if (isFil(s)) lv = 0.6f * gaussf(dg, 3.f * w);
        else {
          lv = gaussf(dg, w);
          if (atEnd && b == n - 1 && (s == S_D8 || s == S_D9)) lv = 1.f;  // touch the far tip
        }
        out[k] = lv;
      }
    } break;

    case NEON: {
      for (int k = 0; k < K; k++) {
        int b = k / NS, s = k % NS;
        if (isFil(s)) {
          float tl = t - S.neonStart[b][s - 12];
          int cnt = 0;
          if (tl >= 0.f) for (float tg : NEON_TOGGLES) if (tl >= tg) cnt++;
          out[k] = (cnt % 2 == 1) ? 0.55f + 0.12f * soft(t / 4.f - 0.1f * SRC[s].order) : 0.f;
        } else {  // a spark on the lead trio as each blade strikes
          float dt = t - S.neonFirst[b];
          out[k] = (SRC[s].grp == LEAD && dt >= 0.f && dt < 0.04f) ? 0.9f : 0.f;
        }
      }
      for (int j = 0; j < 2; j++) {
        float dt = t - S.glitchT[j];
        int b = S.glitchB[j];
        if (S.glitchDrop[j] && dt >= 0.f && dt < 0.09f) {
          for (int s = 12; s < NS; s++) out[b * NS + s] = 0.f;
        } else if (!S.glitchDrop[j] && dt >= 0.f && dt < 0.25f && int(dt / 0.05f) % 2 == 0) {
          out[b * NS + S_RACK2] = 0.f;
        }
      }
    } break;

    case TIDE: {
      const float period = 4.f;
      for (int k = 0; k < K; k++) {
        int b = k / NS, s = k % NS;
        float g = (b + srcU(s)) / n;
        float lv = isFil(s) ? 0.06f : 0.f;
        for (int j = 0; j < 2; j++) {
          float pos = pymod(t / period + j / 2.f, 1.f) * 1.4f - 0.2f;
          if (isFil(s)) lv += 0.6f * gaussf(g - pos, 0.16f);
          else          lv += 0.35f * gaussf(g - (pos - 0.04f), 0.07f);  // trails the swell
        }
        out[k] = lv;
      }
    } break;

    case POWERDOWN: {
      const float drain = 1.6f;
      const float lag = (d - drain - 1.2f) / max(1, n - 1);
      for (int k = 0; k < K; k++) {
        int b = k / NS, s = k % NS;
        float u = srcU(s), tl = t - (n - 1 - b) * lag, lv;
        if (tl < 0.f) lv = isFil(s) ? humFil(t, u) : humLed(t, u);
        else if (tl < drain) {
          float front = 1.05f - easef(tl / drain) * 1.15f;
          if (isFil(s)) lv = 0.45f * easef((front - u) / 0.15f);
          else          lv = (u < front ? 0.12f : 0.f) + 0.9f * gaussf(u - front, 0.07f);
        } else {
          lv = s == S_D1 ? 0.5f * expf(-(tl - drain) / 0.8f) : 0.f;  // ember at the hilt
        }
        out[k] = lv;
      }
    } break;

    default:  // DARK
      for (int k = 0; k < K; k++) out[k] = 0.f;
  }
}

void startScene(ShowState& S, uint8_t scene) {
  S.scene = scene;
  S.sceneStart = strip.now;
  S.last = 0.f;
  const int K = S.n * NS;
  for (int k = 0; k < K; k++) S.frozen[k] = S.state[k] = S.shown[k];
  planScene(S);
}

}  // namespace

// ---------------------------------------------------------------- effect

static void mode_blade_show(void) {
  if (!SEGENV.allocateData(sizeof(ShowState))) { SEGMENT.fill(BLACK); return; }
  ShowState& S = *reinterpret_cast<ShowState*>(SEGENV.data);

  int n = SEGLEN / 10;
  if (n < 1) { SEGMENT.fill(BLACK); return; }
  if (n > MAXB) n = MAXB;
  const uint8_t sel = (SEGMENT.custom1 * (NSCENES + 1)) >> 8;  // 0 = full show, 1..10 = one scene

  if (SEGENV.call == 0 || S.n != n || S.sel != sel) {
    S.n = n;
    S.sel = sel;
    memset(S.shown, 0, sizeof(S.shown));
    startScene(S, sel ? sel - 1 : BREATH);
  }

  const float speed = SEGMENT.speed / 128.f;  // 128 = real time
  float t = (strip.now - S.sceneStart) * 0.001f * speed;
  if (t >= SCENES[S.scene].dur) {
    startScene(S, sel ? sel - 1 : (S.scene + 1) % NSCENES);
    t = 0.f;
  }

  const SceneDef& sc = SCENES[S.scene];
  const int K = n * NS;
  sceneLevels(S, t);

  float dt = t - S.last;
  if (dt < 0.f) dt = 0.f;
  S.last = t;
  const float keepFil = sc.relFil > 0.f ? expf(-dt / sc.relFil) : 0.f;
  const float keepLed = sc.relLed > 0.f ? expf(-dt / sc.relLed) : 0.f;
  const float rise = sc.attack > 0.f ? 1.f - expf(-dt / sc.attack) : 1.f;
  const float mix = t < sc.xfade ? easef(t / sc.xfade) : 1.f;

  for (int k = 0; k < K; k++) {
    float tg = S.target[k], s = S.state[k];
    // rise with the scene's attack, fall with its release, per layer
    s = tg >= s ? s + (tg - s) * rise : tg + (s - tg) * (isFil(k % NS) ? keepFil : keepLed);
    S.state[k] = s;
    S.shown[k] = mix < 1.f ? S.frozen[k] + (s - S.frozen[k]) * mix : s;
  }

  // pack 18 sources per blade into 10 pixels (same as encode() in blade_show.py)
  const float filGain = SEGMENT.intensity / 255.f;
  for (int b = 0; b < n; b++) {
    uint8_t px[10][3] = {};
    for (int s = 0; s < NS; s++) {
      float lv = S.shown[b * NS + s];
      if (lv < 0.f) lv = 0.f;
      const Source& src = SRC[s];
      if (src.ch < 0) {  // filament: all three channels tied, brightness = R+G+B
        int v = lroundf(powf(clampf(lv * filGain), GAMMA) * 765.f);
        if (v > 765) v = 765;
        px[src.px][0] = min(255, v);
        px[src.px][1] = constrain(v - 255, 0, 255);
        px[src.px][2] = constrain(v - 510, 0, 255);
      } else {
        px[src.px][src.ch] = lroundf(powf(clampf(lv), GAMMA) * 255.f);
      }
    }
    for (int p = 0; p < 10; p++) SEGMENT.setPixelColor(b * 10 + p, RGBW32(px[p][0], px[p][1], px[p][2], 0));
  }
  for (int i = n * 10; i < (int)SEGLEN; i++) SEGMENT.setPixelColor(i, BLACK);
}

static const char _data_FX_MODE_BLADE_SHOW[] PROGMEM = "Blade Show@Speed,Filaments,Scene;;;1;sx=128,ix=140,c1=0";

class BladeShowUsermod : public Usermod {
 public:
  void setup() override { strip.addEffect(255, &mode_blade_show, _data_FX_MODE_BLADE_SHOW); }
  void loop() override {}
};

static BladeShowUsermod blade_show;
REGISTER_USERMOD(blade_show);
