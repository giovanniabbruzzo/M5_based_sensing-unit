/**
 * @file display.cpp
 * @author Giovanni Abbruzzo
 * @brief 
 * @version 0.1
 * @date 2022-02-04
 * 
 * @copyright Copyright (c) 2022
 * 
 */
#include "display.h"
#include "alarm_hal.h"

extern app_t app;

TFT_eSprite disp(&M5.Lcd);

static display_wifi_reset_state_t wifiResetDisplayState = DISPLAY_WIFI_RESET_NONE;
static unsigned long wifiResetPromptStart = 0;

/**
 * @brief Init display
 * 
 */
void display_init(void){
    disp.createSprite(320, 240);
    disp.fillSprite(BLACK);
    disp.setTextColor(TXT_COLOR);
    disp.setTextSize(TXT_FONT_SIZE);
    disp.setCursor(0, 0);
    disp.pushSprite(0, 0);

    PRINT("Display width: "+String(disp.width())+", display height: "+String(disp.height()))
}

/**
 * @brief Clear the display
 * 
 */
void display_clear(void){
    disp.fillRect(0,0,disp.width(),disp.height(),BG_COLOR1);
    disp.setCursor(0,0);
    disp.pushSprite(0, 0);
}

void display_println(const char *s){
    // Clear
    disp.fillRect(0,0,disp.width(),disp.height(),BG_COLOR1);
    disp.setCursor(0,0);
    // Update
    disp.println(s);
    disp.pushSprite(0, 0);
}

display_wifi_reset_state_t display_wifi_reset_state(void){
    return wifiResetDisplayState;
}

/**
 * @brief Show the WiFi reset confirmation screen
 *
 */
void display_wifi_reset_prompt(void){
    wifiResetDisplayState = DISPLAY_WIFI_RESET_CONFIRM;
    wifiResetPromptStart = millis();
    app.flags.updateDisplay = 0;
    app.flags.setDisplayOff = 0;
    app.flags.setDisplayOn = 1;
    app.flags.displayAutoTurnOffFlag = 0;

    disp.fillRect(0,0,disp.width(),disp.height(),BG_COLOR1);
    disp.setTextColor(TXT_COLOR);
    disp.setTextSize(TXT_FONT_SIZE);
    disp.setTextWrap(true);
    disp.setCursor(10,10);
    disp.println("WiFi reset requested");
    disp.println("Press once button A to confirm WiFi reset or press button C to cancel reset.");
    disp.println("If no press is done for 30 seconds then the wifi is not reset.");
    disp.pushSprite(0, 0);
}

/**
 * @brief Show the config portal credentials after WiFi reset is confirmed
 *
 */
void display_wifi_reset_instructions(void){
    wifiResetDisplayState = DISPLAY_WIFI_RESET_INSTRUCTIONS;
    app.flags.updateDisplay = 0;

    disp.fillRect(0,0,disp.width(),disp.height(),BG_COLOR1);
    disp.setTextColor(TXT_COLOR);
    disp.setTextSize(TXT_FONT_SIZE);
    disp.setTextWrap(true);
    disp.setCursor(10,10);
    disp.println("WiFi reset started");
    disp.println("Connect to this WiFi SSID:");
    disp.println(WIFI_RESET_AP_SSID);
    disp.println("Password:");
    disp.println(WIFI_RESET_AP_PASSWORD);
    disp.println("Then open http://192.168.4.1");
    disp.println("and enter your new WiFi credentials.");
    disp.pushSprite(0, 0);
}

/**
 * @brief Leave the WiFi reset screen and restore the normal display
 *
 */
void display_wifi_reset_cancel(void){
    wifiResetDisplayState = DISPLAY_WIFI_RESET_NONE;
    app.flags.updateDisplay = 1;
    app.flags.setDisplayOff = 0;
    app.flags.setDisplayOn = 1;
}

/**
 * @brief Process the display data if flag set
 * 
 */
void display_process(void){
    // Keep the WiFi reset screens visible and cancel the confirmation after 30 s
    if(wifiResetDisplayState == DISPLAY_WIFI_RESET_CONFIRM){
        if(millis() - wifiResetPromptStart > WIFI_RESET_PROMPT_TIMEOUT_MS){
            display_wifi_reset_cancel();
        }
        return;
    }
    if(wifiResetDisplayState == DISPLAY_WIFI_RESET_INSTRUCTIONS){
        return;
    }

    if(app.flags.updateDisplay && app.displayState){
        if((app.clock.h < 7) && !app.flags.displayAutoTurnOffFlag){
            app.flags.displayAutoTurnOffFlag = 1;
            app.flags.setDisplayOff = 1;
            return;
        }
        PRINT("Processing display...")
        app.flags.updateDisplay = 0;
        // Clear
        disp.fillRect(0,0,disp.width(),disp.height(),BG_COLOR1);
        // Design the UI
        // Sensor data
        disp.fillRect(10,10,80,70,BG_CLOCK);
        disp.fillRect(120,10,80,70,BG_CLOCK);
        disp.fillRect(230,10,80,70,BG_CLOCK);
        // Clock data
        disp.fillRect(10,90,(disp.width()-20),(disp.height()-100),BG_CLOCK);

        // Update data
        disp.setTextSize(TXT_FONT_SIZE);
        disp.setCursor(15,15);
        disp.print("Temp: ");
        disp.setCursor(15,35);
        disp.print(app.aq.temp);
        disp.setCursor(15,55);
        disp.println("*C");

        disp.setCursor(125,15);
        disp.print("Hum: ");
        disp.setCursor(125,35);
        disp.print(app.aq.hum);
        disp.setCursor(125,55);
        disp.println("%");

        disp.setCursor(235,15);
        disp.print("Gas: ");
        disp.setCursor(235,35);
        disp.print(app.aq.gas_res);
        disp.setCursor(235,55);
        disp.println("KOhms");

        // Update clock
        getStringDate();
        getStringTime();
        disp.setCursor(20,100);
        disp.print(app.clock.dateString);
        disp.setCursor(20,125);
        if(app.alarm.flags.set){
            String alarmTime;
            if(app.alarm.alarmClock.h < 10){
                alarmTime = "0"+String(app.alarm.alarmClock.h)+":";
            }else{
                alarmTime = String(app.alarm.alarmClock.h)+":";
            }
            if(app.alarm.alarmClock.m < 10){
                alarmTime += "0"+String(app.alarm.alarmClock.m);
            }else{
                alarmTime += String(app.alarm.alarmClock.m);
            }
            disp.printf("Alarm set @ %s",alarmTime);
        }else{
            disp.print("No alarm set!");
        }
        disp.setTextSize(7);
        disp.setCursor(60,165);
        disp.print(app.clock.timeString);

        disp.pushSprite(0, 0);
    }else if (!app.displayState && (app.clock.h >= 7)){
        app.flags.displayAutoTurnOffFlag = 0;
        app.flags.setDisplayOn = 1;
    }
}

/**
 * @brief Monitor the display to see if it needs to be turned on or off
 * 
 */
void display_monitor(void){
    if(app.flags.setDisplayOn){
        app.flags.setDisplayOn = 0;
        M5.Lcd.wakeup();
        M5.Lcd.setBrightness(20);
        app.displayState = 1;
        app.timers.displayOffTimer = DISPLAY_OFF_TIMEOUT_TIME_MS;
    }
    if(app.flags.setDisplayOff){
        app.flags.setDisplayOff = 0;
        app.flags.setDisplayOn = 0;
        M5.Lcd.sleep();
        M5.Lcd.setBrightness(0);
        app.displayState = 0;
    }
}