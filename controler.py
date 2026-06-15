import socket
import struct
import threading
import time
import json
import paho.mqtt.client as mqtt

MULTICAST_GRP = '239.255.255.250'
MULTICAST_PORT = 1900
MQTT_BROKER_HOST = "localhost"
MQTT_BROKER_PORT = 1883

class CentralController:
    def __init__(self):
        self.discovered_devices = {} #podaci o uredjajima(senzori i aktuatori) nakon konekcije
        self.running = True

        #inicijalizacija MQTT klijenta
        self.mqtt_client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

        #povezujemo funkcije sa dogadjajima
        self.mqtt_client.on_connect=self.on_mqtt_connect
        self.mqtt_client.on_message=self.on_mqtt_message

        self.temp_high=25.0
        self.temp_low=22.0

        self.window_state=None

        self.motion_enabled=True
    
    def send_msearch(self):
        msg = (
            "M-SEARCH * HTTP/1.1\r\n"
            f"HOST: {MULTICAST_GRP}:{MULTICAST_PORT}\r\n"
            "MAN: \"ssdp:discover\"\r\n"
            "MX: 3\r\n"
            "ST: ssdp:all\r\n"
            "USER-AGENT: CentralController/1.0\r\n"
            "\r\n"
        )
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.sendto(msg.encode(), (MULTICAST_GRP, MULTICAST_PORT))


    def on_mqtt_connect(self,client,userdata,flags,rc,properties):
        #ova funkcija se izvrsava kada se kontroler uspesno poveze na Mosquitto
        if rc==0:
            print("[MQTT] Uspesno povezan na MQTT Broker!")
            #pretplatimo kontroler na temu gde ce uredjaji javljati promene
            self.mqtt_client.subscribe("uredjaji/+/changed")
            #pretplatimo kontroler na temu za aplikaciju za otvaranje prozora
            self.mqtt_client.subscribe("automatizacija/prozor/config")
            #pretplatimo kontroler na temu za aplikaciju za detekciju pokreta
            self.mqtt_client.subscribe("automatizacija/pokret/config")

        else:
            print(f"[MQTT] Greska pri povezivanju, kod:{rc}")


    def on_mqtt_message(self,client,userdata,msg):
        #ova funkcija se izvrsava cim stigne poruka sa bilo koje teme na koju smo pretplaceni
        try:
            if msg.topic=="automatizacija/prozor/config":
                config_payload=json.loads(msg.payload.decode())
                self.temp_high=float(config_payload.get("gornja",self.temp_high))
                self.temp_low=float(config_payload.get("donja",self.temp_low))
                #print(f"\n[KONTROLER-CONFIG] Granice azurirane! Gornja:{self.temp_high} Donja:{self.temp_low}")
                return

            if msg.topic=="automatizacija/pokret/config":
                config_payload=json.loads(msg.payload.decode())
                state=config_payload.get("detekcija","1")
                self.motion_enabled=(state=="1") #True ako je 1, false ako je 0
                status_str="UKLJUCENA" if self.motion_enabled else "ISKLJUCENA"
                #print(f"\n[KONTROLER-CONFIG] Detekcija pokreta je sada: {status_str}")
                return
        
            #dekodiramo dobijeni JSON sa mreze
            payload=json.loads(msg.payload.decode())
            topic_parts=msg.topic.split('/')
            device_name=topic_parts[1] #izvlacimo ime uredjaja iz teme

            #proveravamo da li taj uredjaj uopste postoji u nasem SSDP kesu
            if device_name in self.discovered_devices:
                param=payload.get("parameter")
                val=payload.get("value")
                #azuriramo kes, upisujemo novu vrednost parametra
                #if param in self.discovered_devices[device_name]["state"]:
                self.discovered_devices[device_name]["state"][param]=val
                self.discovered_devices[device_name]["last_seen"]=time.ctime()
                print(f"\n[*] OSVEZEN KES -> Uredjaj:{device_name} | {param} = {val}")
            
                if param=="WindowService":
                    self.window_state=val

                if param=="TempService":
                    current_temp=float(val)
                    status_value=None
                    if current_temp>self.temp_high and self.window_state!="OPEN":
                        status_value="OPEN"
                    elif current_temp<self.temp_low and self.window_state!="CLOSED":
                        status_value="CLOSED"

                    if status_value:
                        command={
                            "service": "WindowService",
                            "parameter": "Status",
                            "value": status_value
                        }

                        window_found=False
                        for device_id,device_info in self.discovered_devices.items():
                            if device_id=="window_actuator":
                                self.mqtt_client.publish(f"uredjaji/{device_id}/command",json.dumps(command))
                                #print(f"[KONTROLER] Temp je {current_temp}C, saljem komandu za {status_value} na prozor {device_id}")
                                window_found=True
                        if not window_found:
                            print(f"[KONTROLER Upozorenje] Pokusavam da posaljem komandu, ali ni jedan prozor nije registrovan preko SSDP-a")
            
                if param=="MotionService":
                    if not self.motion_enabled:
                        #print(f"[KONTROLER] Senzor javlja pokret {val} ali detekcija je ISKLJUCENA u aplikaciji")
                        return
            
                    light_status="ON" if val=="1" else "OFF"
                    light_command={
                        "service": "LightService",
                        "parameter": "Status",
                        "value": light_status
                    }

                    light_found=False
                    for device_id,device_info in self.discovered_devices.items():
                        if device_id=="light_actuator":
                            #saljemo komandu aktuatoru svetla
                            self.mqtt_client.publish(f"uredjaji/{device_id}/command",json.dumps(light_command))
                            #print(f"[KONTROLER] Pokret svetla je {val}, saljem komandu {light_status} na svetlo {device_id}")
                            light_found=True
                    if not light_found:
                        print(f"[KONTROLER Upozorenje] Pokret detektovan, ali aktuator svetla nije registrovan preko SSDP-a")


            else:
                print(f"[MQTT Upozorenje] Stigla poruka za nepoznat uredjaj: {device_name}")

        except Exception as e:
            print(f"[MQTT Greska] Neuspesna obrada poruke: {e}")

    

    def listen_for_updates(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        #slusamo na portu 1900
        sock.bind(('', MULTICAST_PORT))
        
        mreq = struct.pack("4sl", socket.inet_aton(MULTICAST_GRP), socket.INADDR_ANY)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

        while self.running:
            data, addr = sock.recvfrom(2048)
            decoded = data.decode(errors='ignore')
            
            # Izvači USN bez obzira na tip poruke
            device_name = "Unknown"
            if "USN:" in decoded:
                raw_usn = decoded.split("USN:")[1].split("\r\n")[0].strip()
                device_name = raw_usn.replace("uuid:", "").replace("UUID:", "")

                #ako je poruka BYEBYE - brišemo uredjaj iz kesa
                if "ssdp:byebye" in decoded:
                    if device_name in self.discovered_devices:
                        del self.discovered_devices[device_name]
                        print(f"\n[*] BYEBYE: Device {device_name} left.")
                    continue # Prelazimo na sledeći paket

                #cupamo DESCRIPTION ako postoji u poruci
                device_description={}
                if "DESCRIPTION:" in decoded:
                    try:
                        raw_desc=decoded.split("DESCRIPTION:")[1].split("\r\n")[0].strip()
                        device_description=json.loads(raw_desc)
                    except Exception:
                        pass

                #Proveravamo da li je uredjaj potpuno nov za nas kes
                is_new = device_name not in self.discovered_devices
                #Pravimo novu strukturu u kesu za ovaj uredjaj
                if is_new:
                    self.discovered_devices[device_name] = {
                        "last_seen": time.ctime(),
                        "info": device_description,
                        "state": {k: "0" for k in device_description.keys() if k!="id" and k!="group"}
                    }
                
                    # 1. Provera za ALIVE (Automatsko javljanje)
                    if "NOTIFY" in decoded and "ssdp:alive" in decoded:
                        print(f"\n[*] ALIVE: New device {device_name} joined from {addr}")
                else:
                    #ako uredjaj vec postoji samo mu osvezavamo vreme kada je vidjen
                    self.discovered_devices[device_name]["last_seen"]=time.ctime()


    def start(self):
        #PRVO pokrecemo thread za slušanje
        listener_thread = threading.Thread(target=self.listen_for_updates, daemon=True)
        listener_thread.start()

        # Ovo osigurava da je socket spreman pre nego što bilo šta pošaljemo
        time.sleep(1)
        print("Kontroler pokrenut. Skeniram mrezu...")

        try:
            self.mqtt_client.connect(MQTT_BROKER_HOST,MQTT_BROKER_PORT,60)
            #pokrecemo MQTT petlju u posebnoj pozadinskoj niti
            self.mqtt_client.loop_start()
        except Exception as e:
            print("f[GRESKA] Nemoguce povezivanje na MQTT Broker: {e}")
            return
        
        #TEK SADA šaljemo upit
        self.send_msearch()

        # Simulacija rada
        try:
            while True: 
                time.sleep(1)
        except KeyboardInterrupt:
            self.running = False
            self.mqtt_client.loop_stop()
            self.mqtt_client.disconnect()
            print("\nKontroler ugašen.")



if __name__ == "__main__":
    ctrl = CentralController()
    ctrl.start()