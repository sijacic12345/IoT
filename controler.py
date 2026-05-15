import socket
import struct
import threading
import time

MULTICAST_GRP = '239.255.255.250'
MULTICAST_PORT = 1900

class CentralController:
    def __init__(self):
        self.discovered_devices = {} #podaci o uredjajima(senzori i aktuatori) nakon konekcije
        self.running = True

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

                #ako je poruka BYEBYE - brišemo ga odmah i ispisujemo
                if "ssdp:byebye" in decoded:
                    if device_name in self.discovered_devices:
                        del self.discovered_devices[device_name]
                        print(f"[*] BYEBYE: Device {device_name} left.")
                    continue # Prelazimo na sledeći paket

                #Proveravamo da li je uređaj vec poznat
                is_new = device_name not in self.discovered_devices
                # Azuriramo bazu
                self.discovered_devices[device_name] = time.ctime()
                if is_new:
                    # 1. Provera za ALIVE (Automatsko javljanje)
                    if "NOTIFY" in decoded and "ssdp:alive" in decoded:
                        print(f"[*] ALIVE: New device {device_name} joined from {addr}")

    def start(self):
        #PRVO pokrecemo thread za slušanje
        listener_thread = threading.Thread(target=self.listen_for_updates, daemon=True)
        listener_thread.start()
     
        # Ovo osigurava da je socket spreman pre nego što bilo šta pošaljemo
        time.sleep(1)
        
        print("Kontroler pokrenut. Skeniram mrezu...")
        
        #TEK SADA šaljemo upit
        self.send_msearch()
        
        # Pokretanje thread-a za slušanje NOTIFY poruka
        threading.Thread(target=self.listen_for_updates, daemon=True).start()

        # Simulacija rada
        try:
            while True: 
                time.sleep(1)
        except KeyboardInterrupt:
            self.running = False
            print("\nKontroler ugašen.")

if __name__ == "__main__":
    ctrl = CentralController()
    ctrl.start()