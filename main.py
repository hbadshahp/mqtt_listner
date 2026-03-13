# Optimized m.py for GPIO 15 Optocoupler Relay Control
# With safety features, status feedback, and improved reliability

# Global connection objects
mqtt_client = None
wlan = None

#Create MQTT lOCK
import _thread

mqtt_lock = _thread.allocate_lock()

# Relay control state (global for safety watchdog)
relay_state = False
relay_on_time = 0
MAX_ON_DURATION = 300000  # 5 minutes safety timeout (in milliseconds)
last_status_publish = 0
STATUS_PUBLISH_INTERVAL = 5000  # Publish status every 5 seconds

# Connect to WiFi - only when needed
def connect_wifi():
    global wlan
    if wlan is None or not wlan.isconnected():
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        
        if not wlan.isconnected():
            print("Connecting to WiFi...")
            wlan.connect(ssid, password)
            
            retry_count = 0
            while not wlan.isconnected() and retry_count < 30:
                print(".", end="")
                time.sleep(1)
                retry_count += 1
            
            if wlan.isconnected():
                print(f"\nWiFi connected, IP: {wlan.ifconfig()[0]}")
                return True
            else:
                print("\nWiFi connection failed")
                return False
    return True

# Check WiFi connection status
def is_wifi_connected():
    global wlan
    return wlan is not None and wlan.isconnected()

# Publish relay status to MQTT
def publish_relay_status(state_str):
    """Publish current relay state back to MQTT for monitoring"""
    global mqtt_client
    
    try:
        status_topic = "relay_status_215"  # Status feedback topic
        status_msg = {
            "client_id": client_id,
            "relay_state": state_str,
            "timestamp": utime.ticks_ms(),
            "gpio_pin": 15
        }
        json_msg = ujson.dumps(status_msg)
        mqtt_lock.acquire()
        try:
            mqtt_client.publish(status_topic, json_msg)
        finally:
            mqtt_lock.release()
    
        print(f"Status published: {state_str}")
    except Exception as e:
        print(f"Failed to publish status: {e}")

# Publish error messages to MQTT
def publish_error(error_msg):
    """Publish error messages for monitoring and debugging"""
    global mqtt_client
    
    try:
        error_topic = "relay_error_215"  # Error reporting topic
        error_data = {
            "client_id": client_id,
            "error": error_msg,
            "timestamp": utime.ticks_ms()
        }
        json_msg = ujson.dumps(error_data)
        mqtt_lock.acquire()
        try:
            mqtt_client.publish(error_topic, json_msg)
        finally:
            mqtt_lock.release()
        print(f"Error published: {error_msg}")
    except Exception as e:
        print(f"Failed to publish error: {e}")

# OPTIMIZED MQTT Callback - GPIO 15 Control Only
def mqtt_callback(topic, msg):
    """
    Simplified callback for relay control via GPIO 15
    Commands:
        "1" or "ON"  → Turn relay ON (GPIO 15 HIGH)
        "0" or "OFF" → Turn relay OFF (GPIO 15 LOW)
    """
    global relay_state, relay_on_time, OPTOCOUPLER_PIN
    
    print(f"Message received: Topic: {topic}, Msg: {msg}")
    
    try:
        message = msg.decode('utf-8').strip().upper()
        print(f"Decoded message: '{message}'")
        
        # Handle ON commands
        if message in ["1", "ON", "HIGH"]:
            print("Command: Turn relay ON")
            OPTOCOUPLER_PIN.on()
            relay_state = True
            relay_on_time = utime.ticks_ms()
            print("GPIO 15 → HIGH | Relay → ON")
            publish_relay_status("ON")
            
        # Handle OFF commands
        elif message in ["0", "OFF", "LOW"]:
            print("Command: Turn relay OFF")
            OPTOCOUPLER_PIN.off()
            relay_state = False
            relay_on_time = 0
            print("GPIO 15 → LOW | Relay → OFF")
            publish_relay_status("OFF")
            
        # Handle status query
        elif message == "STATUS":
            current_state = "ON" if relay_state else "OFF"
            print(f"Status query: Relay is {current_state}")
            publish_relay_status(current_state)
            
        # Invalid command
        else:
            error_msg = f"Invalid command: {message}. Use '1'/'ON' or '0'/'OFF'"
            print(error_msg)
            publish_error(error_msg)
            
    except Exception as e:
        error_msg = f"Callback error: {e}"
        print(error_msg)
        publish_error(error_msg)

# Safety watchdog - prevents relay from staying ON too long
def safety_watchdog():
    """
    Monitor relay state and auto-shutoff if ON too long
    This prevents relay burnout and ensures safety
    """
    global relay_state, relay_on_time
    
    if relay_state and relay_on_time > 0:
        current_time = utime.ticks_ms()
        duration = utime.ticks_diff(current_time, relay_on_time)
        
        # Check if exceeded maximum ON duration
        if duration > MAX_ON_DURATION:
            print(f"SAFETY ALERT: Relay ON for {duration/1000:.1f}s (max: {MAX_ON_DURATION/1000:.1f}s)")
            print("Auto-shutoff activated!")
            
            # Force relay OFF
            OPTOCOUPLER_PIN.off()
            relay_state = False
            relay_on_time = 0
            
            # Report error
            error_msg = f"Safety shutoff: Max ON duration ({MAX_ON_DURATION/1000}s) exceeded"
            publish_error(error_msg)
            publish_relay_status("OFF_SAFETY")

def mqtt_listener_thread():
    global mqtt_client

    print("MQTT listener thread started")

    while True:

        try:
            if mqtt_client is not None:
                mqtt_client.check_msg()

        except Exception as e:
            print("MQTT listener error:", e)

        utime.sleep_ms(5)

# Connect to MQTT broker
def connect_mqtt():
    global mqtt_client
    if mqtt_client is None:
        try:
            mqtt_client = MQTTClient(client_id, mqtt_server, port=mqtt_port, user=mqtt_user, password=mqtt_password)
            mqtt_client.set_callback(mqtt_callback)
            mqtt_client.connect()
            mqtt_client.subscribe(mqtt_subscribe_topic)
            print(f"Connected to MQTT broker at {mqtt_server}")
            print(f"Subscribed to topic: {mqtt_subscribe_topic}")
            print("Ready to receive relay control commands (0/1, ON/OFF)")
            return True
        except Exception as e:
            print(f"MQTT connection failed: {e}")
            mqtt_client = None
            return False
    return True

# Check MQTT connection
def ensure_mqtt_connected():
    global mqtt_client
    try:
        if mqtt_client is not None:
            mqtt_lock.acquire()
            try:
                mqtt_client.ping()
            finally:
                mqtt_lock.release()
            return True
    except:
        print("MQTT connection lost, reconnecting...")
        mqtt_client = None
        return connect_mqtt()
    return False

# Read die height from Modbus
def readCurrentDieHeight():
    slave_addr = const(0x08)
    starting_address = const(0x00)
    register_quantity = const(2)

    try:
        register_values = m.read_holding_registers(slave_addr, starting_address, register_quantity, signed=False)
        
        if register_values is None or len(register_values) != register_quantity:
            return False, 0.0
        
        combined_value = (register_values[0] << 16) | register_values[1]
        die_height = combined_value * 0.00001
        
        return True, die_height

    except Exception as e:
        print(f"Error reading Modbus registers: {e}")
        return False, 0.0    

# Initialize connections
def initialize_connections():
    print("Initializing connections...")
    
    # Initialize GPIO 15 for optocoupler control
    print("Initializing GPIO 6 (Optocoupler control)...")
    global OPTOCOUPLER_PIN
    OPTOCOUPLER_PIN = Pin(6, Pin.OUT)
    OPTOCOUPLER_PIN.off()  # Safe default state
    print("GPIO 6 initialized: OFF (safe state)")
    
    # Connect to WiFi
    if not connect_wifi():
        raise Exception("Failed to connect to WiFi")
    
    

    # Connect to MQTT
    if not connect_mqtt():
        raise Exception("Failed to connect to MQTT")
    
    _thread.start_new_thread(mqtt_listener_thread, ())
    
    print("All connections established successfully")
    print("="*60)
    print("Relay control ready via GPIO 15 → Optocoupler → 24V Relay")
    print(f"Subscribe topic: {mqtt_subscribe_topic}")
    print("Commands: '1'/'ON' (relay ON), '0'/'OFF' (relay OFF)")
    print(f"Safety timeout: {MAX_ON_DURATION/1000}s")
    print("="*60)

# Shared variables
shared_vars = {
    'object_count': 0,
    'Tag_detected': False,
    'card': "",
    'die_height_str': "0.00"
}

# Fast object detection loop
def fast_object_detection_loop():
    global shared_vars
    
    sensor_pin = Pin(7, Pin.IN)
    previous_sensor_state = sensor_pin.value()
    
    print("Starting FAST object detection loop...")
    
    while True:
        current_sensor_state = sensor_pin.value()
        
        if previous_sensor_state == 0 and current_sensor_state == 1:
            shared_vars['object_count'] += 1
            if shared_vars['Tag_detected']:
                print(f"FAST DETECT: {shared_vars['card']} count={shared_vars['object_count']}")
            else:
                print(f"FAST DETECT: No EPC - count={shared_vars['object_count']}")
        
        previous_sensor_state = current_sensor_state
        utime.sleep_us(100)

# Background tasks loop
def background_tasks_loop():
    global mqtt_client, shared_vars, last_status_publish
    
    baudrate = 115200
    uhf = UHF(baudrate)
    
    curr_card = "NA"
    count = 0
    incount = 0
    
    # Timing variables
    last_die_read = 0
    die_read_interval = 500
    last_mqtt_publish = 0
    mqtt_publish_interval = 200
    last_connection_check = 0
    connection_check_interval = 10000
    last_uhf_read = 0
    uhf_read_interval = 50
    last_safety_check = 0
    safety_check_interval = 1000
    
    client_id_str = str(client_id)
    die_height = 0.0
    last_published_count = 0
    
    print("Starting background tasks loop...")
    print("MQTT callback active for relay control on:", mqtt_subscribe_topic)
    
    while True:
        print("Loop alive")
        current_time = utime.ticks_ms()
        
        # Safety watchdog check
        if utime.ticks_diff(current_time, last_safety_check) >= safety_check_interval:
            safety_watchdog()
            last_safety_check = current_time
        
        # Connection health check
        if utime.ticks_diff(current_time, last_connection_check) >= connection_check_interval:
            if not is_wifi_connected():
                print("WiFi disconnected, reconnecting...")
                if not connect_wifi():
                    continue
            
            if not ensure_mqtt_connected():
                print("MQTT connection check failed")
                continue
                
            last_connection_check = current_time
        
        # Read die height
        if utime.ticks_diff(current_time, last_die_read) >= die_read_interval:
            success, die_height = readCurrentDieHeight()
            if success:
                shared_vars['die_height_str'] = f"{die_height:.2f}"
                
            last_die_read = current_time
        
        # Read UHF RFID
        if utime.ticks_diff(current_time, last_uhf_read) >= uhf_read_interval:
            rev = uhf.single_read()
            
            if rev is not None:
                count = 0
                curr_card = "".join(rev[7:19])
                
                if shared_vars['card'] != curr_card:
                    incount += 1
                    if incount == 8:
                        shared_vars['card'] = curr_card
                        shared_vars['Tag_detected'] = True
                        shared_vars['object_count'] = 0
                        incount = 0
                        print(f"Card detected: {curr_card}")
            else:
                count += 1
                if count >= 100:
                    if shared_vars['Tag_detected']:
                        shared_vars['Tag_detected'] = False
                        shared_vars['object_count'] = 0
                        shared_vars['card'] = ""
                        print("Card removed")
                
            last_uhf_read = current_time
        
        # MQTT publishing
        if utime.ticks_diff(current_time, last_mqtt_publish) >= mqtt_publish_interval:
            # Publish die height data
            card_id_json = {
                "card": curr_card,
                "client_id": client_id,
                "die_height": shared_vars['die_height_str']
            }
            json_msg = ujson.dumps(card_id_json)
            mqtt_lock.acquire()
            try:
                mqtt_client.publish(topic_pub3, json_msg)
            except Exception as e:
                print("MQTT publish failed:", e)
            finally:
                mqtt_lock.release()
                
            # Publish count data
            current_count = shared_vars['object_count']
            
            if current_count != last_published_count:
                if shared_vars['Tag_detected']:
                    count_msg = shared_vars['card'] + " " + client_id_str + str(1) + shared_vars['die_height_str']
                    print(f"Publishing count: {count_msg}")
                else:
                    count_msg = "e00000000000000000000002 " + client_id_str + str(1) + shared_vars['die_height_str']
                    print(f"Publishing no-EPC count: {count_msg}")
                
                mqtt_lock.acquire()
                try:
                    mqtt_client.publish(topic_pub2, count_msg)
                    last_published_count = current_count
                except Exception as e:
                    print("MQTT publish failed:", e)
                finally:
                    mqtt_lock.release()
            
            # Periodic relay status publish
            if utime.ticks_diff(current_time, last_status_publish) >= STATUS_PUBLISH_INTERVAL:
                current_state = "ON" if relay_state else "OFF"
                publish_relay_status(current_state)
                last_status_publish = current_time
                
            last_mqtt_publish = current_time
        
        
        utime.sleep_ms(5)

# Main with threading
def main_with_threading():
    try:
        import _thread
        
        initialize_connections()
        print("Starting with threading...")
        
        _thread.start_new_thread(background_tasks_loop, ())
        utime.sleep_ms(100)
        fast_object_detection_loop()
        
    except ImportError:
        print("Threading not supported, using single-threaded approach")
        main_single_threaded()
    except Exception as e:
        print(f"Threading failed: {e}, using single-threaded approach")
        main_single_threaded()

# Main single-threaded
def main_single_threaded():
    global mqtt_client, shared_vars, last_status_publish
    
    initialize_connections()
    
    baudrate = 115200
    uhf = UHF(baudrate)
    sensor_pin = Pin(8, Pin.IN)
    
    previous_sensor_state = sensor_pin.value()
    curr_card = "NA"
    count = 0
    incount = 0
    fast_cycles = 0
    FAST_CYCLES_PER_SLOW = 20
    
    # Timing
    last_die_read = 0
    die_read_interval = 500
    last_mqtt_publish = 0
    mqtt_publish_interval = 200
    last_connection_check = 0
    connection_check_interval = 10000
    last_safety_check = 0
    safety_check_interval = 1000
    
    client_id_str = str(client_id)
    die_height = 0.0
    last_published_count = 0
    
    print("Starting optimized single-threaded loop...")
    print("MQTT callback active for relay control on:", mqtt_subscribe_topic)
    
    while True:
        # Fast object detection
        current_sensor_state = sensor_pin.value()
        
        if previous_sensor_state == 0 and current_sensor_state == 1:
            shared_vars['object_count'] += 1
            if shared_vars['Tag_detected']:
                print(f"FAST DETECT: {shared_vars['card']} count={shared_vars['object_count']}")
            else:
                print(f"FAST DETECT: No EPC - count={shared_vars['object_count']}")
        
        previous_sensor_state = current_sensor_state
        fast_cycles += 1
        
        # Slow tasks
        if fast_cycles >= FAST_CYCLES_PER_SLOW:
            fast_cycles = 0
            current_time = utime.ticks_ms()
            
            # Safety check
            if utime.ticks_diff(current_time, last_safety_check) >= safety_check_interval:
                safety_watchdog()
                last_safety_check = current_time
            
            # UHF reading
            rev = uhf.single_read()
            if rev is not None:
                count = 0
                curr_card = "".join(rev[7:19])
                
                if shared_vars['card'] != curr_card:
                    incount += 1
                    if incount == 8:
                        shared_vars['card'] = curr_card
                        shared_vars['Tag_detected'] = True
                        shared_vars['object_count'] = 0
                        incount = 0
                        print(f"Card detected: {curr_card}")
            else:
                count += 1
                if count >= 100:
                    if shared_vars['Tag_detected']:
                        shared_vars['Tag_detected'] = False
                        shared_vars['object_count'] = 0
                        shared_vars['card'] = ""
                        print("Card removed")
            
            # Die height reading
            if utime.ticks_diff(current_time, last_die_read) >= die_read_interval:
                success, die_height = readCurrentDieHeight()
                if success:
                    shared_vars['die_height_str'] = f"{die_height:.2f}"
                last_die_read = current_time
            
            # MQTT publishing
            if utime.ticks_diff(current_time, last_mqtt_publish) >= mqtt_publish_interval:
                current_count = shared_vars['object_count']
                
                if current_count != last_published_count:
                    try:
                        if shared_vars['Tag_detected']:
                            count_msg = shared_vars['card'] + " " + client_id_str + str(current_count) + shared_vars['die_height_str']
                            print(f"Publishing: {count_msg}")
                        else:
                            count_msg = "e00000000000000000000002 " + client_id_str + str(current_count) + shared_vars['die_height_str']
                            print(f"Publishing no-EPC: {count_msg}")
                        
                        
                        mqtt_lock.acquire()
                        try:
                            mqtt_client.publish(topic_pub2, count_msg)
                        finally:
                            mqtt_lock.release()
                        last_published_count = current_count
                    except:
                        pass
                
                # Periodic status
                if utime.ticks_diff(current_time, last_status_publish) >= STATUS_PUBLISH_INTERVAL:
                    current_state = "ON" if relay_state else "OFF"
                    publish_relay_status(current_state)
                    last_status_publish = current_time
                        
                last_mqtt_publish = current_time
            
        
        utime.sleep_us(200)

# Main execution
def main():
    while True:
        try:
            main_with_threading()
            
        except KeyboardInterrupt:
            print("\nProgram interrupted by user")
            print("Shutting down relay (safe state)...")
            OPTOCOUPLER_PIN.off()
            break
        except Exception as e:
            print(f"An error occurred: {e}")
            print("Emergency: Setting relay to safe state (OFF)...")
            OPTOCOUPLER_PIN.off()
            print("Waiting 5 seconds before retry...")
            
            global mqtt_client, wlan
            if mqtt_client:
                try:
                    mqtt_client.disconnect()
                except:
                    pass
                mqtt_client = None
            
            time.sleep(5)

# Start the program
if __name__ == "__main__":
    main()

