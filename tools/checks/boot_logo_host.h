/* PC stand-in for the chip's flash under BootLogo.c: erase sets a page to FF, program only
   works on erased cells, and OpsLeft operations from now everything fails. */
#ifndef BOOT_LOGO_HOST_H
#define BOOT_LOGO_HOST_H
#include <stdint.h>
#include <string.h>
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif
API uint8_t Chip[0x80000];
API int OpsLeft = -1, Protected, Unlocked;
#define BL_BYTE(i) Chip[0x7D800 + (i)]
static uint8_t unlock(void) { if (Protected) return 0; Unlocked = 1; return 1; }
static void lock(void) { Unlocked = 0; }
static uint8_t op(void) { if (!Unlocked || !OpsLeft) return 0; if (OpsLeft > 0) OpsLeft--; return 1; }
static uint8_t erase(uint32_t at)
{
  if (!op()) return 0;
  memset(Chip + ((at - 0x08000000u) & ~2047u), 0xFF, 2048);
  return 1;
}
static uint8_t program(uint32_t at, uint16_t v)
{
  uint8_t *p = Chip + (at - 0x08000000u);
  if (!op() || p[0] != 0xFF || p[1] != 0xFF) return 0;
  p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8);
  return 1;
}
#endif
