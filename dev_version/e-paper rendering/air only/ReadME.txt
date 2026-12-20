This folder contains the code base for deploying the ZH-16C air only deco model on a esp32 board with a Waveshare 2.9 inch e-paper ink display. 
The deployment can be done by the following steps:
1. flash the esp32 MCU with the firmware of MicroPython
2. Wire the SPI display connection according to the E-paper status, or change the connection port definition in the code as needed
3. The main.py contains a display test to show the UI display on the e-paper module as a demo purpose, to prove the e-paper display module light up correctly and the frame update timing is as expected. The module is STILL UNDER DEVELOPMENT, please do NOT rely on it for any dive computer deployment purpose
