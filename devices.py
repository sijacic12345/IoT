import socket
import struct
import threading
import time
import json

MULTICAST_GRP = '239.255.255.250'
MULTICAST_PORT = 1900

class SSDPDevice:
    def __init__(self, device_id, group, description):
        self.device_id = device_id
        self.group = group
        self.description = description
        self.state = {k: "0" for k in description.keys() if k != "id" and k != "group"}
        self.running = True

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

    def run(self):
        # Slanje NOTIFY alive pri pokretanju, posalje multicast poruku da je ziv
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    
        notify_msg = self.get_notify_message()
        sock.sendto(notify_msg.encode(), (MULTICAST_GRP, MULTICAST_PORT))
        
        #ispis slanja NOTIFY poruke
        print(f"\n[SENDING NOTIFY] od {self.device_id}:\n{notify_msg}")

        # Slušanje M-SEARCH poruka
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('', MULTICAST_PORT))


        mreq = struct.pack("4sl", socket.inet_aton(MULTICAST_GRP), socket.INADDR_ANY)
        listener.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

        print(f"[Device] {self.device_id} is active...")

        while self.running:
            try:
                listener.settimeout(2.0)
                data, addr = listener.recvfrom(1024)
                if b"M-SEARCH" in data:
                    response_text = self.get_search_response()
                    ispis = (
                        f"\n[STIGAO M-SEARCH] na uređaj: {self.device_id} od adrese {addr}\n"
                        f"---------- ODGOVOR KOJI ŠALJEMO ----------\n"
                        f"{response_text}"
                        f"------------------------------------------\n"
                    )
                    print(ispis)
                    #saljemo odgovor direktno kontroleru
                    sock.sendto(response_text.encode(), addr)
            except socket.timeout:
                continue

    def stop(self):
        self.running = False
        # Slanje byebye
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.sendto(self.get_notify_message("ssdp:byebye").encode(), (MULTICAST_GRP, MULTICAST_PORT))


if __name__ == "__main__":
    #ucitavamo definicije uređaja iz JSON fajla
    try:
        with open('devices_data.json', 'r') as f:
            devices_data = json.load(f)
    except FileNotFoundError:
        print("Greška: Fajl devices.json nije pronađen!")
        devices_data = []
    
    threads = [] #smestamo procese kako bi imali njihovu evidenciju
    all_devices = []
    for d in devices_data:
        dev = SSDPDevice(d["id"], d["group"], d)
        t = threading.Thread(target=dev.run)
        t.start()
        threads.append(t)
        all_devices.append(dev)
        
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[GAŠENJE] Šaljem byebye poruke...")
        # Prolazimo kroz sve kreirane objekte i šaljemo byebye
        for dev in all_devices:
            dev.stop()
            time.sleep(0.5)  
            print("[INFO] Uredjaj ugasen.")