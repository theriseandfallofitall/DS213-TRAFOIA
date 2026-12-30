/********************* DS213 two-fold-scope project addition *******************
  BootLogo.c - see BootLogo.h. Reads the file twice before it erases anything.
*******************************************************************************/
#include "BootLogo.h"

#ifndef BL_HOST                                    /* the PC test brings its own flash */
#include "stm32f10x.h"
#define BL_BYTE(i) (*(const volatile uint8_t *)(BL_BASE + (i)))

static uint8_t wait(void)
{
  uint32_t n = 4000000;                            /* well over the 40 ms a page erase may take */
  while (FLASH->SR & FLASH_SR_BSY) if (!--n) return 0;
  if (FLASH->SR & (FLASH_SR_PGERR | FLASH_SR_WRPRTERR)) return 0;
  return 1;
}
static uint8_t unlock(void)
{
  uint32_t n = 4000000;
  if (!(FLASH->WRPR & 0x80000000u)) return 0;      /* these pages are write protected: leave it so */
  RCC->CR |= RCC_CR_HSION;                         /* the flash writer runs from it */
  while (!(RCC->CR & RCC_CR_HSIRDY)) if (!--n) return 0;
  while (FLASH->SR & FLASH_SR_BSY) if (!--n) return 0;
  FLASH->SR = FLASH_SR_EOP | FLASH_SR_PGERR | FLASH_SR_WRPRTERR;
  if (FLASH->CR & FLASH_CR_LOCK) { FLASH->KEYR = 0x45670123; FLASH->KEYR = 0xCDEF89AB; }
  return !(FLASH->CR & FLASH_CR_LOCK);
}
static void lock(void) { FLASH->CR = FLASH_CR_LOCK; }
static uint8_t erase(uint32_t at)
{
  uint8_t ok;
  FLASH->CR = FLASH_CR_PER;
  FLASH->AR = at;
  FLASH->CR = FLASH_CR_PER | FLASH_CR_STRT;
  ok = wait();
  FLASH->CR = 0;
  return ok;
}
static uint8_t program(uint32_t at, uint16_t v)
{
  uint8_t ok;
  FLASH->CR = FLASH_CR_PG;
  *(volatile uint16_t *)at = v;
  ok = wait();
  FLASH->CR = 0;
  return ok;
}
#endif

/* The bootloader ignores the header, so anything but this exact layout would show as noise. */
static uint8_t headOk(uint32_t i, uint8_t b)
{
  static const struct { uint8_t at, v; } H[] = {
    {0,'B'},{1,'M'},{10,118},{11,0},{12,0},{13,0},{18,0},{19,1},{20,0},{21,0},{22,64},{23,0},{24,0},{25,0},
    {28,4},{29,0},{30,0},{31,0},{32,0},{33,0} };
  uint8_t k;
  for (k = 0; k < sizeof H / sizeof H[0]; k++) if (H[k].at == i) return H[k].v == b;
  return 1;
}

uint8_t BootLogoWrite(uint8_t (*open)(void), int (*next)(void), uint32_t (*size)(void))
{
  uint32_t i, sum = 0, again = 0, at;
  uint8_t  same = 1, code = BL_OK;
  int      a, b;

  if (!open()) return BL_NOFILE;
  if (size() != BL_SIZE) return BL_FORMAT;
  for (i = 0; i < BL_SIZE; i++) {
    if ((a = next()) < 0) return BL_READ;
    if (!headOk(i, (uint8_t)a)) return BL_FORMAT;
    if (BL_BYTE(i) != (uint8_t)a) same = 0;
    sum = (sum << 5 | sum >> 27) + (uint8_t)a;
  }
  if (same) return BL_SAME;
  for (i = BL_SIZE; i < BL_PAGES * BL_PAGE; i++) if (BL_BYTE(i) != 0xFF) return BL_OTHER;
  if (!open()) return BL_READ;                     /* does the disk read the same twice? */
  for (i = 0; i < BL_SIZE; i++) {
    if ((a = next()) < 0) return BL_READ;
    again = (again << 5 | again >> 27) + (uint8_t)a;
  }
  if (again != sum || !open()) return BL_READ;

  if (!unlock()) { lock(); return BL_LOCKED; }
  for (i = 0; i < BL_PAGES && code == BL_OK; i++)
    if (!erase(BL_BASE + i * BL_PAGE)) code = BL_WRITE;
  for (at = 0; at < BL_SIZE && code == BL_OK; at += 2) {
    a = next(); b = next();
    if (a < 0 || b < 0) code = BL_READ;
    else if (!program(BL_BASE + at, (uint16_t)(a | b << 8))) code = BL_WRITE;
  }
  lock();
  for (i = 0, again = 0; i < BL_SIZE; i++) again = (again << 5 | again >> 27) + BL_BYTE(i);
  return code == BL_OK && again != sum ? BL_WRITE : code;
}
