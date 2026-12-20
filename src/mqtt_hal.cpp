#include "mqtt_hal.h"
#include <PubSubClient.h>
#include "defs.h"
#include <WiFi.h>

WiFiClient espClient;
PubSubClient client(espClient);
char mqtt_payload[256];

extern app_t app;

// MQTT broker details
extern const char* mqtt_server;
extern const int mqtt_port;
extern const char* mqtt_user;
extern const char* mqtt_password;
extern const char* mqtt_topic;
extern const char* mqtt_sub_topic;

int mqtt_init(void){
  // Connect to MQTT broker
  client.setServer(mqtt_server, mqtt_port);
  while (!client.connected()) {
    PRINTLN("Connecting to MQTT broker...");
    if (client.connect("M5_unit_1", mqtt_user, mqtt_password )) {
        PRINTLN("Connected to MQTT broker");
        // Subscribe only if a valid topic is configured (empty = no command channel)
        if (strlen(mqtt_sub_topic) > 0) {
            client.subscribe(mqtt_sub_topic);
        } else {
            PRINTLN("No mqtt_sub_topic set, skipping subscription");
        }
    } else {
      PRINT("Failed with state ");
      PRINT(client.state());
      return -1;
    }
  }
  // Send the first message almost immediately after boot. timer_process()
  // runs before app_loop() in each loop, so use a short non-zero delay:
  // the first BME reading happens in app_loop() before the timer expires,
  // and then the normal timer logic sends and resets itself to 60 s.
  app.timers.mqttSendTimer = 100;
  return 0;
}

void mqtt_send(void){
    // Publish temperature and humidity to MQTT broker
    if (client.connected()) {
      snprintf(mqtt_payload, sizeof(mqtt_payload), "{\"TP\": %.2f, \"HM\": %.2f, \"GR\": %.2f}", app.aq.temp, app.aq.hum,app.aq.gas_res);
      client.publish(mqtt_topic, mqtt_payload);
      PRINT("Data sent to MQTT broker topic> ");
      PRINTLN(mqtt_topic);
      PRINT("Payload> ");
      PRINTLN(mqtt_payload);
    }else{
        mqtt_stop();
        mqtt_reconnect();
    }
}

void mqtt_callback(char* topic, byte* message, unsigned int length) {
    PRINT("Message arrived on topic: ");
    PRINT(topic);

    if (String(topic) != String(mqtt_sub_topic)){
        PRINTLN("Topic not allowed, ignoring the message")
        return;
    }

    // PRINT("Message received: ")    
    // PRINT(message)
    // Need to implement the commands yet
}

int mqtt_reconnect(void){
    // Loop until we're reconnected
    if(!client.connected()) {
        PRINT("Attempting MQTT connection...")
        return mqtt_init();
    }
    return 0;
}

void mqtt_loop(void){
    client.loop();    
}

void mqtt_stop(void){
    PRINTLN("Terminating connection with MQTT broker")
    client.disconnect();   
}