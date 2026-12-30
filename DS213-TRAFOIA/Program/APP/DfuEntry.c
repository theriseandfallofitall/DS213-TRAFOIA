/********************* DS213 two-fold-scope project addition *******************
  DfuEntry.c - enter DFU mode from software. Writes no flash.

  The bootloader (V3.73C) prepares the hardware, then starts the app with a plain
  call: "blx r6" at 0x080067F0. The instruction after it opens the DFU screen, so
  an app that returns lands in DFU mode, exactly as if it had refused to start.

  DfuEntryReset() leaves a two-word note at the top of RAM and resets. The reset
  handler below runs before anything has touched the bootloader's RAM. If it finds
  the note it clears it, puts back the bootloader's stack pointer and returns.

  The bootloader stays in DFU mode until power-off, so the independent watchdog is
  started first. It resets the chip about 26 s later (17 to 35 s, its clock is not
  accurate) and the new firmware starts by itself. A reset clears the watchdog.

  A reset alone does not look like unplugging: the PC keeps the old disk and never
  sees the new one. So every start holds both USB lines low for about 0.1 s first.
  The next USB start-up, the bootloader's or the app's, releases them.
*******************************************************************************/
#include "DfuEntry.h"
#include "BackupFmt.h"

#define NOTE_ADDR   0x2000BFF8u         /* above the bootloader's RAM and stack   */
#define NOTE        0x44463231u
#define BOOT_SP     0x20005DD0u         /* its main(): 0x20005DF8 less 40 bytes   */

/* The word at 0x080000FC differs on every scope, so it is left out of the check. */
u8 DfuEntryKnown(void)
{
  return BackupBootCrc((const u8 *)0x08000000) == BK_BOOT_CRC;
}

void DfuEntryReset(void)
{
  __disable_irq();
  ((volatile u32 *)NOTE_ADDR)[0] = NOTE;
  ((volatile u32 *)NOTE_ADDR)[1] = ~NOTE;
  __DSB();
  NVIC_SystemReset();
}

/* The usual start-up, moved here from the library's weak Reset_Handler. */
__attribute__((used, noreturn)) static void AppStart(void)
{
  extern u32 _sidata, _sdata, _edata, _sbss, _ebss;
  extern void SystemInit(void), __libc_init_array(void), main(void);
  u32 *from = &_sidata, *to;
  for(to = &_sdata; to < &_edata; ) *to++ = *from++;
  for(to = &_sbss; to < &_ebss; ) *to++ = 0;
  SystemInit();
  __libc_init_array();
  main();
  while(1) {}
}

/* r4, r5 and lr belong to the bootloader until we know we are staying. */
__attribute__((naked, used)) void Reset_Handler(void)
{
  __asm volatile(
    "  ldr   r0, =0x40021018     \n"    /* GPIOA clock on */
    "  ldr   r1, [r0]            \n"
    "  orr   r1, r1, #4          \n"
    "  str   r1, [r0]            \n"
    "  ldr   r0, =0x40010800     \n"
    "  mov   r1, #0x1800         \n"    /* PA11 and PA12 low, then push-pull 2 MHz */
    "  str   r1, [r0, #0x14]     \n"
    "  ldr   r1, [r0, #4]        \n"
    "  bic   r1, r1, #0xFF000    \n"
    "  orr   r1, r1, #0x22000    \n"
    "  str   r1, [r0, #4]        \n"
    "  ldr   r1, =2400000        \n"    /* 3 cycles or more each: 0.1 s at 72 MHz */
    "3: subs r1, r1, #1          \n"
    "  bne   3b                  \n"
    "  ldr   r0, =%c0            \n"
    "  ldr   r1, [r0]            \n"
    "  ldr   r2, [r0, #4]        \n"
    "  ldr   r3, =%c1            \n"
    "  cmp   r1, r3              \n"
    "  bne   1f                  \n"
    "  mvn   r3, r3              \n"
    "  cmp   r2, r3              \n"
    "  bne   1f                  \n"
    "  movs  r1, #0              \n"
    "  str   r1, [r0]            \n"
    "  str   r1, [r0, #4]        \n"
    "  ldr   r0, =0x40003000     \n"    /* IWDG: start, longest period, reload */
    "  ldr   r1, =0xCCCC         \n"
    "  str   r1, [r0]            \n"
    "  ldr   r1, =0x5555         \n"
    "  str   r1, [r0]            \n"
    "  movs  r1, #6              \n"
    "  str   r1, [r0, #4]        \n"
    "  ldr   r1, =0xFFF          \n"
    "  str   r1, [r0, #8]        \n"
    "2: ldr  r1, [r0, #12]       \n"
    "  cmp   r1, #0              \n"
    "  bne   2b                  \n"
    "  ldr   r1, =0xAAAA         \n"
    "  str   r1, [r0]            \n"
    "  ldr   r0, =%c2            \n"
    "  msr   msp, r0             \n"
    "  bx    lr                  \n"
    "1: b    %c3                 \n"
    "  .ltorg                    \n"
    :: "i"(NOTE_ADDR), "i"(NOTE), "i"(BOOT_SP), "i"(AppStart));
}
/********************************* END OF FILE ********************************/
