import socket
import struct
import threading
import time
import json
import sys
import random
import paho.mqtt.client as mqtt

MULTICAST_GRP = '239.255.255.250'
MULTICAST_PORT = 1900
MQTT_BROKER_HOST = "localhost"
MQTT_BROKER_PORT = 1883


class SSDPDevice:
    def __init__(self, device_id, group, description):
        self.device_id = device_id
        self.group = group
        self.description = description
        self.state = {k: "0" for k in description.keys() if k != "id" and k != "group"}
        self.running = True

        #svaki uredjaj dobija svoj MQTT klijent
        self.mqtt_client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.mqtt_client.on_message=self.on_command_received


    def get_notify_message(self, nts="ssdp:alive"):
        msg = (
            f"NOTIFY * HTTP/1.1\r\n"
            f"HOST: {MULTICAST_GRP}:{MULTICAST_PORT}\r\n"
            f"CACHE-CONTROL: max-age = 1800\r\n"
            f"LOCATION: http://127.0.0.1/{self.device_id}\r\n"
            f"NT: {self.group}\r\n"
            f"NTS: {nts}\r\n"
            f"SERVER: Python/3.9 UPnP/2.0\r\n"
            f"USN: uuid:{self.device_id}\r\n"
            f"BOOTID.UPNP.ORG: 1\r\n"
            f"CONFIGID.UPNP.ORG: 1\r\n"
            f"\r\n"
        )
        return msg


    #poruka koju saljemo kontroleru kao odgovor na M-SEARCH
    def get_search_response(self):
        msg = (
            f"HTTP/1.1 200 OK\r\n"
            f"CACHE-CONTROL: max-age = 1800\r\n"
            f"ST: {self.group}\r\n"
            f"USN: uuid:{self.device_id}\r\n"
            f"LOCATION: http://127.0.0.1/{self.device_id}\r\n"
            f"DESCRIPTION: {json.dumps(self.description)}\r\n" #dodato radi lakšeg prepoznavanja
            f"\r\n"
        )
        return msg


    def simulate_and_publish_data(self):
        #generise nasumicne podatke na osnovu servisa i salje ih kontroleru
        for param in self.state.keys():
            if param=="TempService":
                self.state[param]=f"{room.temperature:.1f}"
            elif param=="MotionService":
                self.state[param]=room.motion_detected

            payload={
                "parameter": param,
                "value": self.state[param]
            }

            topic=f"uredjaji/{self.device_id}/changed"

            try:
                self.mqtt_client.publish(topic,json.dumps(payload))
            except Exception as e:
                print(f"[{self.device_id}] Greska pri slanju na MQTT Broker: {e}")


    def on_command_received(self,client,userdata,msg):
        #ova funkcija se aktivira kada kontroler posalje komandu aktuatoru
        try:
            payload=json.loads(msg.payload.decode())
            topic_parts=msg.topic.split('/')
            sender_id=topic_parts[1]
            msg_type=topic_parts[-1]

            if msg_type=="changed" and sender_id==self.device_id:
                return
            
            if msg_type=="command":
                service=payload.get("service")
                value=payload.get("value")

                if service=="WindowService" or self.device_id=="window_actuator":
                    if value=="OPEN":
                        room.window_open=True
                        self.state[service]="OPEN"
                        print(f"[{self.device_id}] Primio komandu: OTVARAM PROZOR")
                        self.simulate_and_publish_data()
                    elif value=="CLOSED":
                        room.window_open=False
                        self.state[service]="CLOSED"
                        print(f"[{self.device_id}] Primio komandu: ZATVARAM PROZOR")
                        self.simulate_and_publish_data()
                
                elif service=="LightService" or self.device_id=="light_actuator":
                    if value=="ON":
                        room.light_on=True
                        self.state[service]="ON"
                        print(f"[{self.device_id}] Primio komandu: PALIM SVETLO")
                        self.simulate_and_publish_data()
                    elif value=="OFF" and room.light_on==True:
                        room.light_on=False
                        self.state[service]="OFF"
                        print(f"[{self.device_id}] Primio komandu: GASIM SVETLO")
                        self.simulate_and_publish_data()

            elif msg_type=="changed" and sender_id=="window_actuator":
                param=payload.get("parameter")
                val=payload.get("value")

                if self.device_id=="temp_sensor":
                    if param=="WindowService":
                        if val=="OPEN" and room.window_open==False:
                            room.window_open=True
                        elif val=="CLOSED" and room.window_open==True:
                            room.window_open=False
                    
                elif self.device_id=="motion_sensor":
                    if param=="LightService":
                        if val=="ON" and room.light_on==False:
                            room.light_on=True
                        elif val=="OFF" and room.light_on==True:
                            room.light_on=False

        except Exception as e:
            print(f"[{self.device_id}] Greska pri obradi komande: {e}")


    def run(self):
        #povezivanje na MQTT broker
        try:
            self.mqtt_client.connect(MQTT_BROKER_HOST,MQTT_BROKER_PORT,60)
            self.mqtt_client.loop_start()
            self.mqtt_client.subscribe(f"uredjaji/{self.device_id}/command")
            if self.device_id=="temp_sensor":
                self.mqtt_client.subscribe(f"uredjaji/window_actuator/changed")
            elif self.device_id=="motion_sensor":
                self.mqtt_client.subscribe(f"uredjaji/light_actuator/changed")

        except Exception as e:
            print(f"{self.device_id} Nemoguce povezivanje na MQTT Broker: {e}")
            return
            
        # Slanje NOTIFY alive pri pokretanju, posalje multicast poruku da je ziv
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    
        notify_msg = self.get_notify_message()
        sock.sendto(notify_msg.encode(), (MULTICAST_GRP, MULTICAST_PORT))
        
        #ispis slanja NOTIFY poruke
        #print(f"\n[SENDING NOTIFY] od {self.device_id}:\n{notify_msg}")

        # Slušanje M-SEARCH poruka
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('', MULTICAST_PORT))


        mreq = struct.pack("4sl", socket.inet_aton(MULTICAST_GRP), socket.INADDR_ANY)
        listener.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

        print(f"[Device] {self.device_id} is active...")

        last_sent_temp=None
        last_sent_motion=None
        last_notify_time=0

        while self.running:
            current_time=time.time()
            current_temp=f"{room.temperature:.1f}"
            current_motion=room.motion_detected

            if "TempService" in self.state.keys():
                if current_temp!=last_sent_temp:
                    self.simulate_and_publish_data()
                    last_sent_temp=current_temp
                    print(f"[PROMENA DETEKTOVANA] Nova temperatura: {current_temp}C")

            if "MotionService" in self.state.keys():
                if current_motion!=last_sent_motion:
                    self.simulate_and_publish_data()
                    last_sent_motion=current_motion
                    print(f"[PROMENA DETEKTOVANA] Pokret promenjen na: {current_motion}")

            if current_time-last_notify_time>=10:
                notify_msg=self.get_notify_message()
                sock.sendto(notify_msg.encode(),(MULTICAST_GRP,MULTICAST_PORT))
                #print(f"[PING] {self.device_id} poslao prisutnost")
                last_notify_time=current_time
            try:
                listener.settimeout(0.1)
                data, addr = listener.recvfrom(1024)
                if b"M-SEARCH" in data:
                     response_text = self.get_search_response()
                     sock.sendto(response_text.encode(), addr)
            except socket.timeout:
                pass
            time.sleep(1)


    def stop(self):
        self.running = False
        # Slanje byebye
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.sendto(self.get_notify_message("ssdp:byebye").encode(), (MULTICAST_GRP, MULTICAST_PORT))



class VirtualRoom:
    def __init__(self):
        self.temperature=24.0
        self.window_open=False

        self.motion_detected="0"
        self.light_on=False
        self.ticks_since_last_change=0

    def update(self):
        #ova funkcija simulira fiziku prostorije
        if self.window_open:
            self.temperature-=0.2
        else:
            self.temperature+=0.1

        self.ticks_since_last_change+=1
        if self.ticks_since_last_change>=5:
            self.ticks_since_last_change=0
            if self.motion_detected=="0":
                if random.random()<0.4:
                    self.motion_detected="1"
            else:
                if random.random()<0.5:
                    self.motion_detected="0"

room=VirtualRoom()


def room_simulation_loop():
    while True:
        time.sleep(3)
        room.update()



if __name__ == "__main__":
    #ucitavamo definicije uređaja iz JSON fajla
    try:
        with open('devices_data.json', 'r') as f:
            devices_data = json.load(f)
    except FileNotFoundError:
        print("Greška: Fajl devices.json nije pronađen!")
        devices_data = []
        sys.exit(1)

    #proveravamo da li smo prosledili ID uredjaja kroz terminal
    if len(sys.argv)<2:
        print("Upotreba: python devices.py [ID_UREDJAJ]")
        print("Dostupni ID-jevi: ",[d["id"] for d in devices_data])
        sys.exit(1)

    target_id=sys.argv[1]

    #trazimo podatke za samo taj jedan uredjaj
    device_config=next((d for d in devices_data if d["id"]==target_id),None)
    if device_config:
        dev=SSDPDevice(device_config["id"],device_config["group"],device_config)

        if target_id=="motion_sensor" or target_id=="temp_sensor":
            room_thread=threading.Thread(target=room_simulation_loop,daemon=True)
            room_thread.start()

        try:
            dev.run()
        except:
            dev.stop()
            print(f"\n[INFO] Uredjaj {target_id} ugasen")
    else:
        print(f"Uredjaj sa ID-jem {target_id} nije pronadjen")



    