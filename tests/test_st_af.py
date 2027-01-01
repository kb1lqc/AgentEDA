"""eda.extract.st_af: each pin gets the function list of its own row, and a page that does not pair up is refused."""

from pathlib import Path

import pytest

from eda.extract import st_af
from eda.part import ROOT, read_toml

PAGE = """
                                  Table 7. STM32H723 pin and ball descriptions (continued)
                                                                             I/O structure
                                                                                             Notes
                                            Pin name (function                                                                           Additional
                                                                                                            Alternate functions

                                                                                                         I2C2_SDA(boot), I2C5_SDA,
    -          -       10        C3                PF0           I/O        FT_fh             -         OCTOSPIM_P2_IO0, FMC_A0,             -
                                                                                                       TIM23_CH1, ETH_RMII_REF_C
                                                                                                           LK, EVENTOUT
 E1          14        25        F1               NRST           I/O         RST               -                      -                      -
                                                                                                        JTDO/TRACESWO, TIM2_CH2,
                                                                                                             SPI1_SCK/I2S1_CK,
                                                   PB3                                                       SPI3_SCK/I2S3_CK,
 A7          89        133       A7                              I/O        FT_h               -                                            -
                                            (JTDO/TRACESWO)                                            UART7_RX, EVENTOUT
                                                                                                       OCTOSPIM_P2_CLK, FMC_A4,         ADC3_INN5,
    -          -       14        E3                PF4           I/O        FT_ha             -
                                                                                                              EVENTOUT                  ADC3_INP9
"""


def test_each_pin_gets_its_own_row_and_no_additional_function():
    got = st_af.page_functions(PAGE)
    assert got["PF0"] == ["ETH_RMII_REF_CLK", "FMC_A0", "I2C2_SDA", "I2C5_SDA", "OCTOSPIM_P2_IO0", "TIM23_CH1"]  # a broken name joined
    assert got["PB3"] == ["I2S1_CK", "I2S3_CK", "SPI1_SCK", "SPI3_SCK", "TIM2_CH2", "UART7_RX"]  # pin name on another line
    assert got["PF4"] == ["FMC_A4", "OCTOSPIM_P2_CLK"]  # ADC3_INN5 is an additional function, not an alternate one


def test_a_page_whose_rows_and_lists_do_not_pair_up_is_refused():
    with pytest.raises(ValueError, match="I/O rows but"):
        st_af.page_functions(PAGE.replace("LK, EVENTOUT", "LK,"))


@pytest.mark.skipif(not (ROOT / "docs/datasheets/stm32h723ze.pdf").is_file(), reason="datasheet not fetched")
def test_the_stored_file_is_what_the_datasheet_gives():
    assert st_af.main(["STM32H723ZET6", "--check"]) == 0
    af = read_toml(ROOT / "parts/STMicroelectronics/STM32H723ZET6/alternate_functions.toml")
    assert "SPI5_SCK" in af["PF7"] and "USART1_TX" in af["PA9"] and {"FDCAN1_RX", "I2C1_SCL"} <= set(af["PB8"])
    assert "ETH_RMII_REF_CLK" in af["PA1"] and "PC14" in af and "PC15" in af
