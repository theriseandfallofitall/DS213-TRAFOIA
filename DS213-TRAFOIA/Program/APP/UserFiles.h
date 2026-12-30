/********************* DS213 two-fold-scope project addition *******************
  UserFiles.h - files the user copies onto the scope's USB disk:
     WAVE0.TXT .. WAVE9.TXT   generator waveforms (OUT = User)
     LOGO.BMP                 start-up picture
  The two parsers take their bytes from a callback and touch no hardware, so
  tools/checks/test_user_files.py runs them on a PC.
*******************************************************************************/
#ifndef __USERFILES_H
#define __USERFILES_H

  #include <stdint.h>

  #define WAVE_LEN   100        /* points in one generator cycle            */
  #define DAC_LO     205        /* DAC span shared with the built-in waves  */
  #define DAC_HI     3890

  enum { UF_OK, UF_NOFILE, UF_READ, UF_FORMAT, UF_EMPTY, UF_SIZE };

  typedef int  (*UfNext)(void);                /* next byte, or -1 at the end */
  typedef uint8_t (*UfOpen)(void);             /* (re)start at byte 0, 1 = ok */
  typedef void (*UfRow)(uint16_t x, uint16_t y, uint16_t w);
  typedef void (*UfPixel)(uint16_t bgr565);

  /* Text -> one cycle of DAC values. Reads the file twice. */
  uint8_t WaveParse(UfOpen open, UfNext next, uint16_t out[WAVE_LEN], uint16_t *points);
  /* Uncompressed BMP, 1/4/8/24/32 bit, up to maxW x maxH, centred; y = 0 is the bottom */
  uint8_t BmpDraw(UfNext next, uint16_t maxW, uint16_t maxH, UfRow row, UfPixel pixel);
  const char *UserFileError(uint8_t code);

#endif
/********************************* END OF FILE ********************************/
