"""More made-up documents, written to be mixed up: same structure and words, different facts."""

import io

from openpyxl import Workbook

PUMP = """# {model} Pump Service Manual

## Technical data

The {model} delivers up to {flow} litres per minute at a maximum pressure of {pressure} bar. It
weighs {weight} kilograms and runs on {volts} volts. The motor may run for {duty} minutes without a
pause and then needs to cool down for {rest} minutes.

## Installation

Place the pump on a level concrete base. Leave {gap} centimetres of free space on every side, so
that the motor gets enough air. Connect the suction hose first and the pressure hose second.
Tighten the flange bolts crosswise to {torque} newton metres.

## Oil change

Change the oil after the first {first} operating hours and then every {interval} hours. Use {oil}
oil. The housing holds {litres} litres. Let the pump run for five minutes before draining it,
because warm oil carries more dirt out with it.

## Error codes

### Error {c1}

{m1}

### Error {c2}

{m2}

### Error {c3}

{m3}

## Winter storage

Drain the housing completely when temperatures below {frost} degrees Celsius are expected. Store
the pump dry and turn the shaft by hand once a month.

## Spare parts

The seal kit has order number {seal}. The impeller has order number {impeller}. Spare parts are
kept available for {years} years after the last pump of this model was built.
"""

PUMPS = {
    "pump_p200_manual.md": {
        "model": "P200",
        "flow": 180,
        "pressure": 6,
        "weight": 34,
        "volts": 230,
        "duty": 45,
        "rest": 15,
        "gap": 30,
        "torque": 45,
        "first": 50,
        "interval": 1000,
        "oil": "ISO VG 32",
        "litres": "0.8",
        "c1": "E-21",
        "m1": "The suction hose draws in air. Check the hose clamps and the foot valve.",
        "c2": "E-27",
        "m2": "The motor is too hot. Let it cool down for 15 minutes and clean the fan cover.",
        "c3": "E-34",
        "m3": "The pressure sensor is not connected. Push its plug in until it clicks.",
        "frost": 2,
        "seal": "SK-2041",
        "impeller": "IM-2100",
        "years": 10,
    },
    "pump_p300_manual.md": {
        "model": "P300",
        "flow": 320,
        "pressure": 8,
        "weight": 52,
        "volts": 400,
        "duty": 90,
        "rest": 20,
        "gap": 50,
        "torque": 60,
        "first": 100,
        "interval": 1500,
        "oil": "ISO VG 46",
        "litres": "1.4",
        "c1": "E-21",
        "m1": "A phase of the power supply is missing. An electrician has to check the connection.",
        "c2": "E-27",
        "m2": "The oil level is too low. Top up the oil and look for leaks at the shaft seal.",
        "c3": "E-43",
        "m3": "The pump is blocked. Switch off the power and remove the object from the impeller.",
        "frost": 4,
        "seal": "SK-3041",
        "impeller": "IM-3100",
        "years": 12,
    },
    "pump_p350_manual.md": {
        "model": "P350",
        "flow": 410,
        "pressure": 10,
        "weight": 61,
        "volts": 400,
        "duty": 120,
        "rest": 25,
        "gap": 60,
        "torque": 75,
        "first": 100,
        "interval": 2000,
        "oil": "ISO VG 68",
        "litres": "1.9",
        "c1": "E-12",
        "m1": "The control unit has lost its settings. Enter the site code again.",
        "c2": "E-34",
        "m2": "The outlet valve is closed. Open it slowly and reset the control unit.",
        "c3": "E-43",
        "m3": "The bearing temperature is too high. Stop the pump and call the service team.",
        "frost": 4,
        "seal": "SK-3541",
        "impeller": "IM-3500",
        "years": 15,
    },
}

OFFICE = """# {city} Office Guide

## Opening hours

The {city} office is open from {opens} to {closes} on working days. At weekends the door opens only
with a badge that the office manager has activated for that day.

## Wireless network

Guests use the network {wifi}. Reception hands out a code that works for {code}.

## Visitors

Register visitors at least {notice} in advance. They wear a {colour} badge and are met at reception.

## Parking and travel

There are {parking} parking spaces. {travel}

## Meeting rooms

Rooms can be booked for at most {hours} hours. A room that is still empty after {empty} minutes is
released for others. The largest room is called {room} and seats {seats} people.

## In an emergency

The meeting point is {point}. First aiders are reached on extension {aid}. The defibrillator hangs
{defib}.
"""

OFFICES = {
    "office_berlin.md": {
        "city": "Berlin",
        "opens": "07:00",
        "closes": "20:00",
        "wifi": "AcmeGuest-BER",
        "code": "one day",
        "notice": "one day",
        "colour": "yellow",
        "parking": 24,
        "travel": "Staff get the monthly public transport ticket for free.",
        "hours": 3,
        "empty": 10,
        "room": "Spree",
        "seats": 22,
        "point": "the car park behind the building",
        "aid": 3112,
        "defib": "next to the lift on floor 2",
    },
    "office_lisbon.md": {
        "city": "Lisbon",
        "opens": "08:00",
        "closes": "19:30",
        "wifi": "AcmeGuest-LIS",
        "code": "one week",
        "notice": "two days",
        "colour": "green",
        "parking": 8,
        "travel": "Half of the monthly metro pass is repaid with the salary.",
        "hours": 2,
        "empty": 15,
        "room": "Tejo",
        "seats": 16,
        "point": "the square in front of the bakery",
        "aid": 5160,
        "defib": "at reception",
    },
    "office_oslo.md": {
        "city": "Oslo",
        "opens": "07:30",
        "closes": "18:00",
        "wifi": "AcmeGuest-OSL",
        "code": "three days",
        "notice": "four hours",
        "colour": "blue",
        "parking": 12,
        "travel": "All parking spaces have chargers for electric cars, and charging is free.",
        "hours": 4,
        "empty": 10,
        "room": "Fjord",
        "seats": 30,
        "point": "the bus stop across the road",
        "aid": 7730,
        "defib": "in the canteen",
    },
    "office_leeds.md": {
        "city": "Leeds",
        "opens": "08:00",
        "closes": "18:30",
        "wifi": "AcmeGuest-LDS",
        "code": "one day",
        "notice": "one day",
        "colour": "red",
        "parking": 40,
        "travel": "Cyclists find showers and lockers in the basement.",
        "hours": 2,
        "empty": 20,
        "room": "Aire",
        "seats": 18,
        "point": "the lawn beside the canal",
        "aid": 2095,
        "defib": "beside the main stairs",
    },
}

SUPPLIER = """# Framework Contract: {name}

Contract number {number}. It covers {what}.

## Term

The contract runs from {start} to {end}. {renewal} Either side may end it with {notice} months'
notice.

## Prices and payment

Invoices are paid within {pay} days. Prices are fixed for {fixed} months and may then rise by at
most {rise} percent a year.

## Service levels

{service}

## Liability

Liability is limited to {cap} euros for each case of damage. The limit does not apply to
deliberate acts.

## Contact

Questions about this contract go to the {role}. Complaints are answered within {answer} working
days.
"""

SUPPLIERS = {
    "contract_northfreight.md": {
        "name": "Northfreight",
        "number": "NF-2024-118",
        "what": "road transport of finished pumps to customers in Europe",
        "start": "1 March 2024",
        "end": "28 February 2027",
        "renewal": "It then renews itself for one year at a time.",
        "notice": 6,
        "pay": 30,
        "fixed": 12,
        "rise": 4,
        "service": "At least 96 percent of deliveries arrive on the agreed day. For each late"
        " delivery Northfreight pays back 5 percent of the freight price.",
        "cap": "500,000",
        "role": "Head of Logistics",
        "answer": 3,
    },
    "contract_helix_cloud.md": {
        "name": "Helix Cloud",
        "number": "HC-2025-031",
        "what": "hosting of the customer portal and its database",
        "start": "1 July 2025",
        "end": "30 June 2028",
        "renewal": "It does not renew itself.",
        "notice": 3,
        "pay": 14,
        "fixed": 24,
        "rise": 3,
        "service": "The portal is available 99.9 percent of each month. Below that, Helix Cloud"
        " credits 10 percent of the monthly fee. Critical faults are worked on within 30 minutes.",
        "cap": "2,000,000",
        "role": "Head of IT",
        "answer": 1,
    },
    "contract_paperleaf.md": {
        "name": "Paperleaf",
        "number": "PL-2023-007",
        "what": "office supplies for all sites",
        "start": "1 January 2023",
        "end": "31 December 2026",
        "renewal": "It can be extended once, by two years, in writing.",
        "notice": 2,
        "pay": 60,
        "fixed": 6,
        "rise": 8,
        "service": "Orders placed before noon arrive the next working day. Orders above 80 euros"
        " are delivered free of charge.",
        "cap": "50,000",
        "role": "Office Manager",
        "answer": 5,
    },
}

SECURITY = """# Information Security Policy, Version {version}

In force from {start}. {note}

## Screen lock

Computers lock themselves after {lock} minutes without use. Lock the screen by hand whenever you
leave the desk.

## Removable media

{usb}

## Security incidents

Report every security incident to the security team within {report} hours. This includes emails
sent to the wrong person.

## Classification

Documents are marked {classes}. {rule}

## Access reviews

Managers check who can use their systems every {review} months and remove access that is no longer
needed.
"""


def security(version: int) -> bytes:
    old = version == 3
    return SECURITY.format(
        version=version,
        start="1 May 2023" if old else "1 February 2026",
        note="It is replaced by any later version." if old else "It replaces version 3.",
        lock=15 if old else 5,
        usb="USB sticks are allowed if they are encrypted."
        if old
        else "USB sticks are no longer allowed. Use the file transfer service instead.",
        report=24 if old else 4,
        classes="public, internal or confidential"
        if old
        else "public, internal, confidential or strictly confidential",
        rule="Confidential documents are never sent by email."
        if old
        else "Strictly confidential documents are read only on company devices.",
        review=12 if old else 6,
    ).encode()


OPERATIONS = """# Operations Manual

## Order handling

Every order starts in the sales system. The sales team checks the customer number, the delivery
address and the credit limit before it confirms anything. A new customer gets a credit limit of
10,000 euros, which the finance team raises after three paid invoices. Orders above the limit stay
on hold until finance has released them, and the customer is told on the same day that there is a
delay.

Once an order is confirmed, planning reserves the material. Standard pumps are built from stock
parts and leave the factory within 12 working days. Special versions need drawings that the
customer has signed, and take eight weeks from the day the signature arrives. Planning does not
accept signatures by telephone. If a part is missing, planning informs sales, and sales offers the
customer either a partial delivery or a new date. Partial deliveries never cost the customer extra.

Changes to an order are free until production has started. After that, each change costs a flat
fee of 250 euros, and the delivery date moves by at least five working days. A cancelled order is
free of charge before production, costs 30 percent of the price during production, and can no
longer be cancelled once the pump has passed its final test. The sales manager may waive these
costs once a year for each customer, and writes the reason into the order.

On the day of dispatch the customer receives the tracking number, the test report and the invoice
in one message. Pumps for customers outside the European Union also need an export declaration,
which logistics files at least two working days before the truck arrives. The driver signs for the
number of crates, never for their contents. Orders are archived automatically 90 days after the
last invoice has been paid.

## Returns and repairs

Customers announce every return first and receive a return number that starts with RMA. Parcels
without this number are stored for 20 days and then sent back at the customer's cost. The number
is valid for six weeks. A pump must be drained and rinsed before it is packed, because leftover
liquid is a danger to the people who open the crate. Pumps that carried chemicals need a signed
cleaning certificate as well.

In the workshop, a technician photographs the crate before opening it and records the serial
number. The first inspection takes place within three working days. After it the customer receives
a cost estimate, which is valid for 30 days. The inspection costs 85 euros, and this amount is
taken off the bill if the repair goes ahead. If the customer does not answer within the 30 days,
the pump is sent back as it is.

Repairs under warranty have priority over paid repairs, and express repairs have priority over
both. An express repair is finished within 48 hours and costs an extra 40 percent. Every repaired
pump runs on the test bench for two hours. Repaired parts carry a new warranty of 12 months, while
the warranty on the rest of the pump keeps its old end date. Parts that were replaced belong to
the customer, who can ask for them within 14 days. Afterwards they are recycled.

If the same fault comes back within three months, the second repair is free, whatever the cause.
The workshop manager then writes a short report, and the quality team looks for a pattern once a
quarter.

## Quality inspection

Incoming castings are checked in samples. From each delivery, eight pieces are measured at five
points. If one piece is outside the tolerance, another 20 are measured. If two or more of all the
measured pieces are outside it, the whole delivery is blocked and the supplier is informed within
one working day. Blocked goods are stored behind the red line in hall C, and only the quality
manager may release them.

During assembly, each station checks the work of the station before it. The torque wrenches are
calibrated every six months. A wrench that has been dropped is taken out of use at once, even when
no damage can be seen, and is calibrated before anybody uses it again. Finished pumps are tested
with water at one and a half times their maximum pressure for ten minutes. No drop is allowed. The
noise is measured at a distance of one metre and may not be higher than 72 decibels.

Test reports are kept for 11 years. They are signed by the tester and by a second person, who has
not worked on the same pump. A pump that fails twice is taken apart completely, and its parts are
marked with yellow paint so that they are not used by mistake.

Complaints from customers are entered on the day they arrive. The quality team sends a first reply
within two working days and a final report within 15. The final report names the cause, what was
done about it, and how the team will notice if it happens again. The most common cause last year
was damage in transport, followed by wrong installation.

## Warehouse safety

Only people with a valid licence drive the forklifts. The licence is checked every year in
January. The speed limit inside the halls is 6 kilometres an hour, and pedestrians always have the
right of way. Forklifts are parked with the fork on the ground and without the key. The battery
charging area is a no-smoking zone, and nobody eats or drinks there.

Safety shoes are required everywhere beyond the yellow line. Helmets are required under the crane
and in the high-bay area. Visitors get both at the gate and are never left alone. Loads heavier
than 25 kilograms are lifted by two people or with a hoist. Shelves are loaded with at most 900
kilograms for each level, heavy goods at the bottom.

Spilled oil is covered with binding agent straight away, and the used agent goes into the blue
barrels. Gas bottles are chained to the wall. Emergency exits are checked every Monday by the
shift leader, who signs the list at the door. Accidents and near misses are reported on the same
shift, also when nobody was hurt. The safety officer reads the reports every week and shares the
lessons at the monthly meeting.

During the night shift at least two people are in each hall. Anyone who works alone for a short
time carries an alarm device, which calls for help when it doesn't move for 90 seconds.
"""

MINUTES = """# Management Meeting, {month} 2026

## Figures

Revenue in {before} was {revenue} million euros, against a plan of {plan} million. {comment}

## Decisions

{decisions}

## Next steps

{steps}
"""

MEETINGS = {
    "minutes_2026_01.md": {
        "month": "January",
        "before": "December",
        "revenue": "4.1",
        "plan": "4.4",
        "comment": "Two large orders moved into the new year.",
        "decisions": "The trade fair in Milan is cancelled. The Leeds office gets a second meeting"
        " room. Hiring in sales is paused until April.",
        "steps": "The Head of Sales presents a new forecast in February.",
    },
    "minutes_2026_02.md": {
        "month": "February",
        "before": "January",
        "revenue": "4.7",
        "plan": "4.5",
        "comment": "The postponed orders were delivered.",
        "decisions": "The price of the P300 rises by 3 percent on 1 May. The customer portal gets"
        " a Portuguese version. A new test bench is bought for 86,000 euros.",
        "steps": "The Head of IT names a supplier for the translation by 15 March.",
    },
    "minutes_2026_03.md": {
        "month": "March",
        "before": "February",
        "revenue": "4.3",
        "plan": "4.6",
        "comment": "Delivery problems with castings cost about a week of production.",
        "decisions": "A second supplier for castings is chosen by June. Hiring in sales starts"
        " again. The summer party takes place in Lisbon on 19 June.",
        "steps": "The quality manager visits two foundries in April.",
    },
}

MACHINE_DE = """# Betriebsanweisung Drehmaschine DM-40

## Vor dem Start

Tragen Sie eine Schutzbrille und eng anliegende Kleidung. Handschuhe sind an der laufenden Maschine
verboten. Prüfen Sie den Not-Halt vor jeder Schicht.

## Störungen

Leuchtet die rote Lampe, ist die Schutztür nicht geschlossen. Blinkt die gelbe Lampe, fehlt
Kühlmittel. Füllen Sie höchstens 12 Liter nach.

## Reinigung

Entfernen Sie Späne nur mit dem Handfeger, niemals mit Druckluft. Die Führungen werden jeden
Freitag geölt.
"""

REORGANIZATION = """# Reorganization Plan (Strictly Confidential)

## Leeds

The Leeds office closes on 30 September 2027. Its 41 employees are offered jobs in Berlin or a
payment of one month's salary for each year of service.

## Announcement

The works council is informed on 11 January 2027. Until then nobody outside the project team may
know about the plan, whose code name is Lighthouse.
"""

GLOBEX_PUMP = """# Globex Service Notes: P300

## Error codes

### Error E-21

Globex staff restart the pump twice and then call the Globex hotline on 8800.

### Error E-27

Globex pumps show this code when the filter is full. Replace the filter with part GF-12.

## Oil change

Globex changes the oil every 700 hours.
"""

RETENTION = (
    ("Job applications (rejected)", "6 months", "People Operations"),
    ("Employment contracts", "10 years after leaving", "People Operations"),
    ("Working time records", "2 years", "People Operations"),
    ("Invoices", "10 years", "Finance"),
    ("Bank statements", "10 years", "Finance"),
    ("Travel expense reports", "8 years", "Finance"),
    ("Tax returns", "12 years", "Finance"),
    ("Customer contracts", "6 years after the end", "Legal"),
    ("Non-disclosure agreements", "5 years after the end", "Legal"),
    ("Patent files", "20 years", "Legal"),
    ("Security camera recordings", "72 hours", "Facilities"),
    ("Visitor lists", "4 weeks", "Facilities"),
    ("Access badge logs", "90 days", "Facilities"),
    ("Server logs", "30 days", "IT"),
    ("Support tickets", "3 years", "IT"),
    ("Newsletter sign-ups", "until withdrawn", "Marketing"),
    ("Website statistics", "14 months", "Marketing"),
    ("Accident reports", "5 years", "Safety officer"),
)

PARTS = ("Seal ring", "Shaft", "Fan cover", "Foot valve", "Flange", "Control unit", "Bearing")
SIZES = ("small", "medium", "large", "extra large")
WAREHOUSES = ("Hall A", "Hall B", "Hall C")


def sheet(title: str, *rows: tuple[object, ...]) -> bytes:
    workbook = Workbook()
    page = workbook.active
    page.title = title
    for row in rows:
        page.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def retention_xlsx() -> bytes:
    return sheet("Retention", ("Record", "Kept for", "Responsible"), *RETENTION)


def price_list_xlsx() -> bytes:
    """84 rows that look alike, with numbers that follow from the row number."""
    rows: list[tuple[object, ...]] = []
    for model in ("P200", "P300", "P350"):
        for part in PARTS:
            for size in SIZES:
                number = len(rows)
                price = 12 + number * 37 % 480
                stock, hall = number * 13 % 97, WAREHOUSES[number % 3]
                rows.append((f"AC-{4100 + number * 7}", model, part, size, price, stock, hall))
    header = ("Article", "Pump", "Part", "Size", "Price EUR", "In stock", "Location")
    return sheet("Spare parts 2026", header, *rows)


def files() -> list[tuple[str, str, str, bytes]]:
    """Tenant, collection, name, content."""
    texts = {name: PUMP.format(**values) for name, values in PUMPS.items()}
    texts |= {name: OFFICE.format(**values) for name, values in OFFICES.items()}
    texts |= {name: SUPPLIER.format(**values) for name, values in SUPPLIERS.items()}
    texts |= {name: MINUTES.format(**values) for name, values in MEETINGS.items()}
    texts |= {"operations_manual.md": OPERATIONS, "drehmaschine_dm40.md": MACHINE_DE}
    contents = {name: content.encode() for name, content in texts.items()}
    contents |= {
        "security_policy_v3.md": security(3),
        "security_policy_v4.md": security(4),
        "retention_schedule.xlsx": retention_xlsx(),
        "spare_parts_2026.xlsx": price_list_xlsx(),
    }
    return [
        *(("acme-test", "general", name, content) for name, content in contents.items()),
        ("acme-test", "hr", "reorganization_plan.md", REORGANIZATION.encode()),
        ("globex-test", "general", "globex_p300_notes.md", GLOBEX_PUMP.encode()),
    ]
