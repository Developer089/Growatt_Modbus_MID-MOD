[English](README.md) | **Čeština**

# Growatt MOD/MID Modbus TCP pro Home Assistant

Lokální integrace Home Assistantu pro **třífázové hybridní měniče Growatt MOD / MID TL3-XH**. Čte data z měniče přes **Modbus TCP** a zpřístupňuje údaje o FV, síti, spotřebě a baterii jako senzory, k tomu několik zapisovatelných nastavení — bez cloudu a bez účtu Growatt.

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Integration](https://img.shields.io/badge/type-local__polling-brightgreen.svg)](#)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00.svg?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/developer089)
[![SolarML pilot](https://img.shields.io/badge/SolarML-pilotn%C3%AD%20program-F7B500.svg)](https://solarml.cz/pilot?utm_source=github&utm_medium=readme&utm_campaign=growatt)

> Toto je **vlastní repozitář**. Není ve výchozím katalogu, takže ho přidáte odkazem — viz [Instalace](#instalace).

> [!WARNING]
> **Přecházíte z verze 1.x? Neaktualizujte přes HACS ani Marketplace, neodinstalovávejte ji a nemažte nejdřív její záznam**, ani když to Marketplace doporučí: odinstalace by smazala vaše entity. Udělejte si zálohu, postupujte podle [Přechod z verze 1.x na 2.0](#přechod-z-verze-1x-na-20) a po restartu potvrďte **Převzít**. Bez tohoto kroku nová verze nic nezaznamenává.

## Chytřejší řízení se SolarML (pilotní program)

SolarML je doplněk pro Home Assistant, který podle předpovědi výroby FVE, spotřeby domácnosti a cen elektřiny plánuje a řídí baterii, měnič, wallbox a ohřev. U měničů Growatt MOD / MID TL3-XH zatím komunikuje s měničem přes vlastní spojení Modbus TCP, ne přes entity této integrace: nabíjení ze sítě, držení baterie a prodej do sítě plánuje přes časová okna Battery First a Grid First. Čtení je ověřené na měniči MOD TL3-XH s baterií APX; řízení se zatím ověřuje. Integrace zůstává plně použitelná i bez SolarML.

Hledáme pilotní testery s měniči Growatt. **[Přihlásit se do pilotu →](https://solarml.cz/pilot?utm_source=github&utm_medium=readme&utm_campaign=growatt)**

---

## Vlastnosti

- 100% **lokální čtení** přes Modbus TCP — žádná data neopouštějí vaši síť.
- **Průvodce nastavením** s testem spojení: název zařízení, adresa, port, Modbus Unit ID a interval čtení. Bez úprav YAML.
- **Senzory** pro FV stringy, odběr a dodávku do sítě, spotřebu, výkon baterie a čítače energie (použitelné v panelu Energie), data z BMS a data jednotlivých bateriových modulů (až šest).
- **Ovládání** jako nativní entity: nabíjení ze sítě, SOC pro ukončení nabíjení a vybíjení, limity nabíjení ze sítě, režim a míra omezení přetoků, nabíjecí a vybíjecí výkon baterie, režim časového úseku 1.
- Řízeno čitelnou **YAML mapou registrů**, kterou můžete nahradit vlastní.
- Nízkoúrovňové **služby** pro zápis do libovolného holding registru.
- Stažení **diagnostiky** pro hlášení chyb (adresa zařízení je v ní skrytá).
- Lze přidat více měničů vedle sebe; každý má vlastní zařízení.

## Podporované měniče

| Měnič | Stav |
|-------|------|
| Growatt **MOD 20KTL3-XH** s baterií **APX** | Otestováno — na tomto hardwaru je integrace vyvíjena. |
| Ostatní modely řady Growatt **MOD / MID TL3-XH** | **Neotestováno.** Mapa registrů je určena pro ně, takže mohou fungovat rovnou, nebo budou potřebovat úpravy ve vlastní mapě. Zprávy o zkušenostech jsou vítány. |

Ostatní řady Growatt (SPH, MIN/TL-XH, SPF, …) přiložená mapa registrů nepokrývá.

Potřebujete cestu přes Modbus TCP k portu RS485 Modbus na měniči, typicky převodník RS485 na Ethernet/Wi-Fi.

---

## Instalace

### Home Assistant 2026.11 a novější — Marketplace

Home Assistant 2026.11 nahradil HACS vestavěným **Marketplace**.

1. Přejděte do **Nastavení ▸ Marketplace** (pouze administrátoři).
2. Zvolte **Add from link** a zadejte `https://github.com/Developer089/Growatt_Modbus_MID-MOD`. Pokud se zeptá na **Type**, zvolte **Integration**.
3. Otevřete stránku repozitáře a zvolte **Install**.
4. **Restartujte Home Assistant.**
5. Přejděte do **Nastavení ▸ Zařízení a služby ▸ Přidat integraci** a vyhledejte **Growatt MOD/MID Modbus TCP**.

### Home Assistant starší než 2026.11 — HACS (vlastní repozitář)

1. V Home Assistantu otevřete **HACS**.
2. Otevřete nabídku vpravo nahoře **⋮ → Custom repositories**.
3. Přidejte URL repozitáře `https://github.com/Developer089/Growatt_Modbus_MID-MOD` a zvolte kategorii **Integration**.
4. V seznamu najděte **Growatt MOD/MID Modbus TCP** a zvolte **Download**.
5. **Restartujte Home Assistant.**
6. Přejděte do **Nastavení ▸ Zařízení a služby ▸ Přidat integraci** a vyhledejte **Growatt MOD/MID Modbus TCP**.

Vyžaduje Home Assistant **2024.11** nebo novější.

### Ruční instalace

1. Zkopírujte složku `custom_components/growatt_mid_mod` z tohoto repozitáře do konfiguračního adresáře Home Assistantu, aby vznikla cesta `/config/custom_components/growatt_mid_mod/`.
2. **Restartujte Home Assistant.**
3. Přidejte integraci přes **Nastavení ▸ Zařízení a služby ▸ Přidat integraci → „Growatt MOD/MID Modbus TCP"**.

Knihovnu `pymodbus` nainstaluje Home Assistant automaticky podle manifestu.

---

## Konfigurace

### Formulář nastavení

| Pole | Výchozí | Poznámky |
|------|---------|----------|
| **Název zařízení** | `Growatt` | Název zařízení v Home Assistantu; názvy entit jím začínají. Při přidání více měničů použijte různé názvy. |
| **Host (IP adresa)** | — | IP adresa nebo jméno převodníku Modbus TCP. |
| **Port** | `502` | TCP port převodníku. |
| **Unit ID** | `1` | Modbus adresa měniče (0–247). |
| **Interval čtení (ms)** | `10000` | Jak často se čtou všechny registry, **50–20000 ms**. |
| **Cesta k YAML mapě** | `EMBEDDED` | Ponechte beze změny pro přiloženou mapu, nebo zadejte cestu k vlastní mapě — viz [Vlastní mapa registrů](#vlastní-mapa-registrů). |

Po odeslání se integrace připojí a přečte jeden input registr (3000, a pokud nepřijde odpověď, pak 0); nikdy nezapisuje. Počítá se jakákoli odpověď měniče, i chybová odpověď Modbus. *Nelze se připojit* znamená, že selhalo TCP spojení (adresa/port); *neodpovídá* znamená, že převodník spojení přijal, ale pro toto Unit ID nic neodpovědělo (Unit ID, zapojení).

### Možnosti

Otevřete integraci a zvolte **Nastavit**. Po uložení se integrace znovu načte.

| Možnost | Výchozí | Poznámky |
|---------|---------|----------|
| **Interval čtení (ms)** | `10000` | 50–20000 ms. |
| **Typ přenosu** | `tcp` | `tcp` je standardní Modbus TCP. `rtutcp` posílá RTU rámce přes TCP socket, pro převodníky, které sériová data předávají beze změny. `rtutcp` byl ověřen s `pymodbus` 3.0.2 až 3.16.2 pouze proti lokálnímu testovacímu serveru; **nebyl testován se skutečným převodníkem ani měničem**. |
| **Posun adres** | `0` | Odečte se od každé adresy registru před odesláním; pro převodníky, které mapu posouvají. |
| **Přenosová rychlost / bitů na bajt / parita / stop bity** | `9600` / `8` / `N` / `1` | Ponecháno kvůli stávajícím záznamům; **nepoužívá se**. Nastavení sériové linky patří převodníku, ne TCP spojení. |

### Přechod z verze 1.x na 2.0

> **Nejdřív nemažte starý záznam ani neodinstalovávejte verzi 1.x.** Patří k nim vaše ID entit, názvy a oblasti. Po aktualizaci musíte sami potvrdit jeden krok: **Přidat integraci ▸ Převzít**.

Verze 2.0.0 mění doménu integrace z `growatt_modbus` na `growatt_mid_mod`, protože původní název už používají jiné integrace pro Growatt. Nová verze starou instalaci převezme: ID entit, názvy, oblasti, vypnuté entity, nastavení, historie, dlouhodobé statistiky i panel Energie zůstanou, jak jsou.

1. **Udělejte si zálohu**: **Nastavení ▸ Systém ▸ Zálohy**, včetně databáze. Pokud databáze běží na jiném stroji (například MariaDB), zálohujte ji tam.
2. **Zkopírujte novou složku ručně**, i když používáte HACS nebo Marketplace: stáhněte `growatt_mid_mod.zip` z [vydání](https://github.com/Developer089/Growatt_Modbus_MID-MOD/releases/tag/v2.0.0) a rozbalte ho do `/config/custom_components/growatt_mid_mod/`. Složku `growatt_modbus` nechte na místě. Přes HACS ani Marketplace zatím neaktualizujte. Marketplace (Home Assistant 2026.11 a novější) tuto aktualizaci kvůli změně domény odmítne a doporučí odinstalaci a novou instalaci. **Nedělejte to**, smazalo by to vaše entity.
3. **Restartujte Home Assistant.**
4. Přejděte do **Nastavení ▸ Zařízení a služby ▸ Přidat integraci**, zvolte **Growatt MOD/MID Modbus TCP** a potvrďte **Převzít stávající instalaci**. Nic nevyplňujete. Máte-li více měničů, opakujte tento krok pro každý.
5. **Zkontrolujte**, že entity mají stejná ID a aktuální hodnoty a že statistiky i panel Energie pokračují.
6. V automatizacích, skriptech a přehledech změňte akce `growatt_modbus.…` na `growatt_mid_mod.…`. Připomene to upozornění v **Nastavení ▸ Systém ▸ Opravy**. Staré názvy převzetím přestanou fungovat. V nastavení loggeru použijte `custom_components.growatt_mid_mod`.
7. **Teprve potom odstraňte starou verzi:**
   - **Ruční kopírování**: smažte složku `/config/custom_components/growatt_modbus`.
   - **HACS**: nepoužívejte *Remove*. Teď v HACS aktualizujte na 2.0.0 a složku `growatt_modbus` potom smažte ručně.
   - **Marketplace**: odinstalujte v něm starou verzi, kterou už nic nepoužívá, a repozitář nainstalujte znovu, aby vám chodily další aktualizace. Nový záznam zůstane.

Přechod byl vyzkoušen se simulovaným měničem, ne se skutečným. Postup pro HACS a Marketplace vychází ze čtení jejich zdrojového kódu a nebyl vyzkoušen.

**Mezi restartem a převzetím:** dokud existuje složka `growatt_modbus`, verze 1.x zaznamenává dál, než převzetí potvrdíte. Pokud složka chybí, **do převzetí se nic nezaznamenává**. Home Assistant pak také hlásí, že integrace `growatt_modbus` nebyla nalezena, a nabízí odstranění jejího záznamu: **neodstraňujte ho** a proveďte krok 4. Energie, kterou měnič mezitím napočítal, se neztratí, přičte se s dalším čtením.

**Když se něco nepovede:** zavření dialogu nic nezmění. Pokud převzetí selže, vše se vrátí zpět, starý záznam funguje dál a nový ukáže důvod; zkusíte to znovu jeho opětovným načtením. Nový záznam můžete také smazat a začít znovu.

**Návrat na 1.x** po převzetí: obnovte zálohu z kroku 1. Nová instalace 1.x bez zálohy vytvoří nové entity. Data zaznamenaná po záloze se ztratí, pokud je v ní i databáze.

**Pokud jste starý záznam už smazali nebo verzi 1.x odinstalovali:** historie a statistiky stále existují, jsou uložené pod ID entit. Do 30 dnů přidejte integraci znovu a zadejte údaje pro připojení a stejný název zařízení. Na Home Assistantu 2025.7 a novějším pak nastavení nabídne **obnovení smazané instalace**: entity dostanou zpět svá ID, názvy a oblasti. Název a oblast samotného zařízení, možnosti integrace a automatizace, které používají *zařízení*, je potřeba nastavit znovu. Na starších verzích nebo po 30 dnech přejmenujte entity na původní ID ručně.

### Přechod ze starších verzí

Záznamy vytvořené staršími verzemi fungují dál bez nutnosti integraci přidávat znovu: starý `scan_interval` v sekundách se převede na milisekundy (a omezí na 20 s) a záznam bez názvu zařízení se zobrazí jako `Growatt`. Unikátní ID entit se nemění.

### Jak probíhá čtení

V každém cyklu se čtou jen registry, které patří nějaké **povolené** entitě (počítá se i ovládací prvek: potřebuje svůj registr zpětného čtení). **Zakažte entity, které nepotřebujete – jejich registry se pak nečtou.** Registry se seskupují do co nejmenšího počtu požadavků: jeden požadavek pokryje až 125 registrů a může zahrnout i nepoužité registry mezi nimi, protože na pomalé sběrnici RS485 stojí každý další požadavek mnohem víc než pár slov navíc (8 požadavků, když je povoleno vše z přiložené mapy). Počet požadavků a registrů za cyklus je v souboru diagnostiky a v logu na úrovni debug. Blok registrů, který neodpoví, neovlivní ostatní. Pokud měnič blok odmítne, čte se blok po jednotlivých registrech, takže jeden registr chybějící ve vašem firmwaru neskryje své sousedy; registr, který selhává opakovaně, se zkouší znovu každých 5 minut. Velmi krátký interval čtení znamená velký provoz na sběrnici RS485; pro většinu použití stačí několik sekund. Po zápisu se 5 sekund zobrazuje zapsaná hodnota, potom opět hodnota přečtená z měniče.

---

## Entity

Následující seznam odpovídá tomu, co vytvoří přiložená `map.yaml`: 107 senzorů a 11 ovládacích prvků. Názvy entit jsou uvedeny anglicky, tak jak se zobrazují v Home Assistantu.

### Senzory

| Oblast | Entity |
|--------|--------|
| FV | PV1 / PV2 Voltage, Current a Power; PV Input Power |
| Síť | Power From Grid, Power To Grid |
| Spotřeba | Load Power |
| Baterie | Battery SOC, Battery Charge Power, Battery Discharge Power |
| Energie — dnes | Today User Consumption, Energy Of User Load Today, Energy To Grid Today, Battery Charge Today, Battery Discharge Today, Energy From AC Charge Today |
| Energie — celkem | Generate Energy Total, PV Energy Total, Energy Of User Load Total, Energy To User Load Total, Energy To Grid Total, Battery Charge Total, Battery Discharge Total, Energy From AC Charge Total, Energy Of System Output |
| BMS | BMS Status, BMS SOC, BMS State Of Health, BMS Battery Voltage / Current / Temperature, BMS Max Charge / Discharge Current, BMS Charge / Discharge Voltage Limit, BMS Cell Voltage Max / Min, BMS Cycle Count, Battery Load Voltage |
| Bateriové moduly 1–6 | Pro každý modul: State, SOC, SOH, Voltage, Current, Power, Cell Voltage Max / Min, Max / Min Temperature |
| Diagnostika | Work Mode, Active Priority, Firmware Version, Export Limit Mode (read), Export Power Rate (read) |

Entity pro šest bateriových modulů se vytvářejí vždy; ty pro moduly, které nemáte, zakažte. Senzory zpětného čtení, o které se opírají ovládací prvky (`Export … (read)` a automaticky přidané senzory `RB …`), jsou ve výchozím stavu **zakázané**.

**Active Priority** (input registr 3144: Load First / Battery First / Grid First) je namapován podle dokumentace protokolu, ale **nebyl ověřen** na skutečném měniči. Pokud měnič hlásí něco jiného, senzor zobrazí surové číslo.

### Ovládací prvky

| Typ | Entita | Registr | Hodnoty |
|-----|--------|---------|---------|
| Přepínač | Grid Charge | holding 3049 | zapnuto / vypnuto |
| Výběr | Export Limit Mode | holding 122 | Disabled, Smartmeter, CT clamp |
| Číslo | Export Power Rate | holding 123 | −100 … 100 %, krok 0,1 |
| Číslo | Battery Charge Power | holding 3047 | 0 … 100 % |
| Číslo | Battery Discharge Power | holding 3036 | 0 … 100 % |
| Číslo | Charge Stop SOC | holding 3048 | 1 … 100 % |
| Číslo | Charge Stop SOC from Grid | holding 3312 | 0 … 100 % |
| Číslo | Max Charge Power from Grid | holding 3311 | 0 … 30 kW, krok 0,1 |
| Číslo | Discharge Stop SOC (Grid First) | holding 3037 | 1 … 100 % |
| Číslo | Discharge Stop SOC (Grid First, on-grid) | holding 3067 | 1 … 100 % |
| Výběr | Period 1 Mode (full day) | holding 3038–3039 (32 bitů) | Load priority, Battery priority, Grid priority — **přepisuje časový úsek 1**, viz níže |

Všechny ovládací prvky jsou v kategorii **Konfigurace** daného zařízení.

Ovládací prvky zobrazují hodnotu přečtenou zpět z měniče. Pokud registr nelze přečíst, prvek zobrazí **neznámý** stav místo poslední hodnoty, kterou měl; číslo zobrazí **neznámý** stav také tehdy, když registr obsahuje hodnotu mimo výše uvedený rozsah. Integrace zapisuje nastavení jen tehdy, když ho změníte — nikdy při startu ani sama od sebe.

**Period 1 Mode (full day)** není prostý přepínač priority. Výběr možnosti přepíše **časový úsek 1** jako celek: povolený, 00:00–23:59, se zvolenou prioritou. Cokoli úsek 1 obsahoval předtím — jiné časy nebo zakázaný stav — se nahradí. Entita zobrazuje **neznámý** stav, když úsek 1 obsahuje cokoli jiného než jedno z těchto tří celodenních nastavení. Časové úseky 2–9 zůstávají beze změny.

**Discharge Stop SOC (Grid First)** a **Discharge Stop SOC (Grid First, on-grid)** jsou pojmenovány podle dokumentace protokolu: registr 3037 je „Stop Discharge soc when Grid First" (V1.39 s. 46) a registr 3067 je „Stop Discharge soc when Grid First and on-grid" (s. 48). Jiné komunitní integrace označují 3037 jako mez pro ostrovní provoz (off-grid). Který z obou registrů firmware MOD v které situaci používá, **není ověřeno**.

> **Zapisovatelná nastavení se ukládají do EEPROM měniče**, která má omezený počet zápisových cyklů. Měňte je, když se opravdu něco mění — **nezapisujte** je z automatizace, která běží v těsné smyčce (například při každé změně výkonu). Totéž platí pro služby zápisu uvedené níže.

> Ovládací prvky zapisují přímo do nastavení měniče. Hodnotu si před změnou zkontrolujte.

## Nabíjení baterie ze sítě

<!-- BATTERY-CHARGING-FROM-GRID:START -->
Aby se baterie nabíjela ze sítě, musí současně platit tři věci:

1. **Grid Charge** je zapnuto. Tím se měniči vůbec povolí nabíjet baterii ze strany AC.
2. Je aktivní **časový úsek s prioritou baterie**. Nastavte **Period 1 Mode (full day)** na *Battery priority*. Tím se časový úsek 1 přepíše na povolený, 00:00–23:59, s prioritou baterie, a nahradí se cokoli, co úsek 1 obsahoval. V režimu priority zátěže nebo priority sítě měnič ze sítě nenabíjí.
3. Baterie je **pod limity nabíjení** popsanými dále.

Potom nastavte limity:

- **Charge Stop SOC** — nabíjení se ukončí, když baterie dosáhne tohoto stavu nabití.
- **Charge Stop SOC from Grid** — druhá mez, která platí jen pro nabíjení ze sítě. **Platí nižší z obou hodnot**: při Charge Stop SOC 100 % a Charge Stop SOC from Grid 55 % se nabíjení ze sítě zastaví na 55 %. Aplikace ani portál Growatt toto nastavení nezobrazují, proto ho zkontrolujte, když se nabíjení ze sítě zastaví dřív, než čekáte.
- **Max Charge Power from Grid** — horní mez výkonu odebíraného ze sítě pro nabíjení, v kW.
- **Battery Charge Power** — míra nabíjecího výkonu v režimu priority baterie, v %.

| Entita | Registr | Jednotka | Rozsah |
|--------|---------|----------|--------|
| Grid Charge (přepínač) | holding 3049 | — | zapnuto / vypnuto |
| Period 1 Mode (full day) (výběr) | holding 3038–3039 | — | Load priority / Battery priority / Grid priority |
| Charge Stop SOC | holding 3048 | % | 1–100 |
| Charge Stop SOC from Grid | holding 3312 | % | 0–100 |
| Max Charge Power from Grid | holding 3311 | kW (0,1 kW na jednotku) | 0–30 |
| Battery Charge Power | holding 3047 | % | 0–100 |

Nabíjení ze sítě ukončíte vypnutím **Grid Charge** nebo vrácením **Period 1 Mode (full day)** na *Load priority*.

Co je třeba vědět, než se na to spolehnete:

- **Registry 3311 a 3312 nejsou ve veřejném protokolu Growatt (Modbus RTU Protocol II V1.39).** Pocházejí z jiných komunitních integrací, kde byly potvrzeny na měniči MOD 10KTL3-XH. Starší firmware je mít nemusí; obě entity pak čtou 0 nebo se zobrazí jako neznámé a zbytek integrace funguje dál.
- **Max Charge Power from Grid je experimentální.** Nikdo nezveřejnil měření, které by ukázalo, že se nabíjecí výkon na měniči MOD registrem 3311 skutečně řídí.
- Měnič, na kterém limit nebyl nikdy nastaven, může v registru 3311 hlásit 65535 (6553,5 kW). Entita pak zobrazuje **neznámý** stav, dokud nezadáte hodnotu; integrace sama nic nezapisuje.
- **Period 1 Mode (full day) na nejnovějším firmwaru:** u firmwaru, který hlásí protokol VPP 2.05, bylo zaznamenáno, že zápisy do registrů časových úseků 3038–3059 jsou přijaty a během několika sekund se vrátí zpět. Pokud Period 1 Mode (full day) přeskakuje zpět, je to tímto a časový úsek je třeba nastavit v aplikaci Growatt.
- **Period 1 Mode (full day) nahrazuje časový úsek 1.** Výběr možnosti zapíše úsek 1 jako povolený, 00:00–23:59, se zvolenou prioritou; pouze noční okno nebo zakázaný úsek 1, který jste nastavili jinde, se přepíše, takže nabíjení ze sítě je pak povoleno celý den. Entita zobrazuje neznámý stav, dokud úsek 1 obsahuje cokoli jiného.
- **Tato nastavení si měnič ukládá.** Nezapisujte je z rychlých automatizací; jsou určena pro několik změn denně.
<!-- BATTERY-CHARGING-FROM-GRID:END -->

---

## Vlastní mapa registrů

Integrace je řízena YAML mapou. Chcete-li místo přiložené použít vlastní:

1. Zkopírujte `custom_components/growatt_mid_mod/map.yaml` na místo, které přežije aktualizace, například `/config/growatt_mid_mod_map.yaml`, a upravte ji.
2. Při přidávání integrace zadejte tuto cestu do pole **Cesta k YAML mapě**.

Co je dobré vědět:

- Vlastní mapa přiloženou mapu zcela **nahrazuje**; nespojují se.
- Cesta se nastavuje při vytvoření záznamu a není součástí možností. Po úpravě souboru integraci znovu načtěte.
- Pokud soubor neexistuje, použije se přiložená mapa a do logu se zapíše varování.
- `unique_id` položky neměňte — identifikuje entitu v Home Assistantu.

Mapa má dva seznamy:

```yaml
sensors:
  - name: Battery SOC
    unique_id: battery_soc
    register_type: input        # input nebo holding
    address: 3171
    count: 1                    # 1 = 16 bitů, 2 = 32 bitů (vyšší slovo první)
    scale: 1
    unit_of_measurement: "%"
    device_class: battery
    state_class: measurement
    signed: false
    # volitelné: mask: 0xFF                 bitová maska použitá před znaménkem a měřítkem
    # volitelné: options: {0: "Standby"}    převod hodnoty na text
    # volitelné: entity_category: diagnostic

controls:
  - type: number                # switch, select, number, number32 nebo select32
    name: "Battery Charge Power"
    unique_id: battery_charge_power
    register_type: holding
    address: 3047
    min: 0
    max: 100
    step: 1
    unit_of_measurement: "%"
    write_factor: 1             # zapsaná hodnota = hodnota entity × write_factor
    entity_category: config
    # volitelné: read_unique_id: <unique_id senzoru>   senzor, který hlásí aktuální hodnotu
```

Ovládací prvek na holding registru bez `read_unique_id` dostane automaticky skrytý senzor zpětného čtení (`rb_<unique_id>`), takže zobrazuje hodnotu uloženou v měniči.

Služba `growatt_mid_mod.log_mapping` zapíše skutečně používanou mapu do logu na úrovni `info` (zapnete ji nastavením loggeru v části [Řešení potíží](#řešení-potíží)).

---

## Služby

| Služba | Pole | Co dělá |
|--------|------|---------|
| `growatt_mid_mod.write_register` | `address`, `value` (0–65535) | Zapíše jeden holding registr (funkční kód 06). |
| `growatt_mid_mod.write_registers` | `address`, `values` (seznam) | Zapíše po sobě jdoucí holding registry (funkční kód 16). |
| `growatt_mid_mod.write_u32` | `address`, `value` (0–4294967295), `word_order` (výchozí `high_low`, nebo `low_high`) | Zapíše 32bitovou hodnotu do dvou registrů. |
| `growatt_mid_mod.log_mapping` | — | Zapíše do logu cestu k aktivní mapě a výsledné senzory a ovládací prvky (úroveň `info`). |

Adresy jsou čísla registrů z dokumentace protokolu; posun adres z možností se použije automaticky.

```yaml
action: growatt_mid_mod.write_register
data:
  address: 3047
  value: 50
```

Při **více než jednom** nakonfigurovaném měniči nejsou služby adresovány konkrétnímu měniči: působí na záznam, který byl načten jako poslední. Pokud potřebujete zacílit na konkrétní měnič, použijte entity.

Výše uvedené varování o EEPROM platí i pro tyto služby.

---

## Řešení potíží

- **„Nelze se připojit" ve formuláři nastavení** — zkontrolujte IP adresu a port převodníku a to, že se k němu Home Assistant dostane. Mnoho převodníků přijímá jen jednoho TCP klienta najednou, proto nejdřív zastavte ostatní Modbus klienty.
- **„Připojeno, ale neodpovídá"** — převodník je dosažitelný, ale měnič neodpovídá: zkontrolujte Unit ID, zapojení RS485 (prohozené A/B) a nastavení sériové linky převodníku.
- **Entity jsou nedostupné** — poslední čtení selhalo. Integrace se v dalším cyklu sama znovu připojí; důvod hledejte v logu.
- **Hodnoty vypadají posunutě nebo špatně** — převodník možná posouvá adresy; zkuste možnost **Posun adres**. U jiného než testovaného měniče se může některý registr lišit — upravte ho ve [vlastní mapě registrů](#vlastní-mapa-registrů).
- **Ovládací prvek zobrazuje „neznámý"** — registr se nepodařilo přečíst (váš firmware ho mít nemusí; log to oznámí po třech neúspěšných pokusech a integrace to zkouší znovu každých 5 minut), číslo obsahuje hodnotu mimo rozsah entity, nebo časový úsek 1 obsahuje jiný rozvrh než tři celodenní nastavení.
- **Ovládací prvek po změně přeskočí zpět** — měnič hodnotu odmítl nebo hlásí jinou. Hodnota přečtená z měniče má přednost 5 sekund po zápisu; odmítnuté zápisy se logují jako varování.
- **Chyby na sběrnici při krátkém intervalu čtení** — interval čtení prodlužte.

Ladicí logování:

```yaml
logger:
  logs:
    custom_components.growatt_mid_mod: debug
    pymodbus: debug
```

Když zakládáte [issue](https://github.com/Developer089/Growatt_Modbus_MID-MOD/issues), přiložte soubor diagnostiky (**Nastavení ▸ Zařízení a služby ▸ integrace ▸ ⋮ ▸ Stáhnout diagnostiku**) a uveďte, jaký máte měnič a baterii.

---

## Licence

[MIT](LICENSE). Tento projekt není spojen se společností Growatt ani jí není podporován; název je použit jen k označení měničů, se kterými integrace komunikuje.

## Podpora

Integrace je zdarma a s otevřeným kódem. Pokud vám ušetřila čas, můžete mi koupit kávu — je to zcela dobrovolné.

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00.svg?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/developer089)
