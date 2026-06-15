import json
import time
import sys
import paho.mqtt.client as mqtt

MQTT_BROKER_HOST="127.0.0.1"
MQTT_BROKER_PORT=1883

def app():

    #kreiranje MQTT za CLI aplikaciju
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

    try:
        client.connect(MQTT_BROKER_HOST,MQTT_BROKER_PORT,60)
        client.loop_start() #pokrecemo pozadinsku petlju za MQTT
        print("[CLI] Uspesno povezivanje na MQTT Broker")
    except Exception as e:
        print(f"[CLI] Greska pri povezivanju na broker: {e}")
        sys.exit(1)

    print("\n---- DOBRODOSLI U PAMETNU KUCU - KORISNICKI INTERFEJS ----")
    print("-------------------------------------------------------------")
   

    while True:
        try:
            print("\n1. Regulator temperature")
            print("2. Regulator senzora pokreta")
            print("3. Izlaz iz aplikacije")
            
            choice=input("Izaberite opciju (1-3): ").strip()

            if choice=="1":

                print("\n--REGULATOR TEMPERATURE--")
                high_input=input("Unesite temperaturu za OTVARANJE prozora:")
                low_input=input("Unesite temperaturu za ZATVARANJE prozora:")

                high=float(high_input)
                low=float(low_input)

                if low>=high:
                    print("[GRESKA] Temperatura zatvaranja ne moze biti veca ili jednaka temperaturi otvaranja")
                    continue

                #pakujemo podatke u JSON payload
                payload={
                    "gornja": high,
                    "donja": low
                }

                #saljemo (publish) na temu koju kontroler slusa
                client.publish("automatizacija/prozor/config",json.dumps(payload))
                print(f"[CLI->MQTT] Poslata nova konfiguracija na temu")

            elif choice=="2":
                print("\n--REGULATOR SENZORA POKRETA--")
                print("1-UKLJUCI detekciju pokreta")
                print("0-ISKLJUCI detekciju pokreta")
                state_input=input("Unesite opciju (0 ili 1):").strip()

                if state_input not in ["0","1"]:
                    print("[GRESKA] Neispravan unos! Morate uneti 1 ili 0")
                    continue
                
                payload={
                    "detekcija": state_input
                }

                client.publish("automatizacija/pokret/config",json.dumps(payload))
                status_str="AKTIVAN" if state_input=="1" else "DEAKTIVIRAN"
                print(f"[CLI->MQTT] Senzor pokreta je postavljen na {status_str}")

            elif choice=="3":
                print("\n[INFO] Gasenje CLI aplikacije...")
                client.loop_stop()
                client.disconnect()
                break

            else:
                print("[INFO] Nepostojeca opcija molimo vas izaberice broj od 1 do 3")

            time.sleep(1)

        except ValueError:
            print("[GRESKA] Molimo vas unesite ispravne brojeve")
        except KeyboardInterrupt:
            print("\n[INFO] Gasenje CLI aplikacije...")
            client.loop_stop()
            client.disconnect()
            break


if __name__=="__main__":
    app()