// Runs the Blade Show effect on the host with WLED stand-ins (inc/wled.h).
// usage: show_host FRAMES [SCENE_SLIDER] [FRAME_MS]   -> one line of 40 px x RGB per frame
#include "../usermods/blade_show/blade_show.cpp"
#include <cstdio>
FakeSeg seg; FakeStrip strip;
int main(int argc, char** argv) {
  int frames = atoi(argv[1]);
  unsigned ms = argc > 3 ? atoi(argv[3]) : 20;
  seg.px.assign(40, 0);
  if (argc > 2) seg.custom1 = atoi(argv[2]);
  for (int f = 0; f < frames; f++) {
    strip.now = (unsigned long)f * ms;
    mode_blade_show(); seg.call++;
    for (int i = 0; i < 40; i++) { uint32_t c = seg.px[i]; printf("%u %u %u%c", (c>>16)&255, (c>>8)&255, c&255, i == 39 ? '\n' : ' '); }
  }
}
