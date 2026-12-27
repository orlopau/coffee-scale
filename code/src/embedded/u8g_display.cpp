#ifndef NATIVE

#include <U8g2lib.h>

#include "display.h"
#include "ui/u8g2_canvas.h"
#include "data/bitmaps.h"
#include "constants.h"

static U8G2_SH1107_64X128_F_HW_I2C u8g(U8G2_R1, U8X8_PIN_NONE, PIN_I2C_SCL, PIN_I2C_SDA);
// All frames go through this canvas, so unchanged frames are not resent over I2C.
static U8g2Canvas u8gCanvas(u8g.getU8g2());

Canvas &Display::canvas() { return u8gCanvas; }

void Display::drawOpener()
{
    u8g.clearBuffer();

    const int width = u8g.getDisplayWidth();
    u8g.drawXBM((width - brewOsLogoWidth) / 2, 6, brewOsLogoWidth, brewOsLogoHeight, brewOsLogoBits);

    u8g.setFont(u8g_font_6x12);
    constexpr char company[] = "Extract Labs";
    u8g.drawStr((width - u8g.getStrWidth(company)) / 2, 47, company);
    u8g.drawStr((width - u8g.getStrWidth(FIRMWARE_VERSION)) / 2, u8g.getDisplayHeight() - 3, FIRMWARE_VERSION);

    u8gCanvas.flush();
}

void Display::begin()
{
    u8g.setBusClock(1000000);
    u8g.begin();
    u8gCanvas.invalidate();
}

#endif
