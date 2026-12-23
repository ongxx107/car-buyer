"""Model catalogue the synthetic inventory is generated from.

Makes, models and engine lines are real so that web research about a listing returns
meaningful results. Prices and power figures are rounded approximations chosen to
produce a plausible spread — they are not manufacturer data.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Engine:
    label: str
    fuel: str
    kw: int
    drivetrain: str = "fwd"
    range_km: int | None = None  # electric range, for EVs and plug-in hybrids
    since: int | None = None  # first model year this engine is offered


@dataclass(frozen=True)
class CarModel:
    make: str
    model: str
    body: str
    seats: int
    base_price: int  # approximate new price in EUR for the entry engine
    years: tuple[int, int]
    engines: tuple[Engine, ...]
    doors: int | None = None


def E(
    label: str,
    fuel: str,
    kw: int,
    drivetrain: str = "fwd",
    range_km: int | None = None,
    since: int | None = None,
) -> Engine:
    """Short constructor that keeps the table below readable."""
    return Engine(label, fuel, kw, drivetrain, range_km, since)


P, D, H, PH, EV = "petrol", "diesel", "hybrid", "plug_in_hybrid", "electric"

# Makes whose used cars are mostly automatic.
PREMIUM_MAKES = {"Audi", "BMW", "Mercedes-Benz", "Volvo", "Porsche", "Tesla", "Cupra"}

# Trim lines per make, from entry level to best equipped.
TRIMS: dict[str, tuple[str, ...]] = {
    "Volkswagen": ("Life", "Style", "Elegance", "R-Line"),
    "Audi": ("basis", "advanced", "S line", "S line Black Edition"),
    "BMW": ("Advantage", "Sport Line", "Luxury Line", "M Sport"),
    "Mercedes-Benz": ("Style", "Progressive", "Avantgarde", "AMG Line"),
    "Opel": ("Edition", "Elegance", "GS Line", "Ultimate"),
    "Ford": ("Trend", "Titanium", "ST-Line", "Vignale"),
    "Skoda": ("Active", "Ambition", "Style", "Sportline"),
    "SEAT": ("Reference", "Style", "Xcellence", "FR"),
    "Cupra": ("Base", "V", "VZ", "VZ Edition"),
    "Renault": ("Evolution", "Techno", "Intens", "Esprit Alpine"),
    "Peugeot": ("Active", "Allure", "GT", "GT Pack"),
    "Citroën": ("Live", "Feel", "Shine", "XTR"),
    "Toyota": ("Comfort", "Team D", "Style", "Lounge"),
    "Hyundai": ("Select", "Trend", "Prime", "N Line"),
    "Kia": ("Edition 7", "Vision", "Spirit", "GT-Line"),
    "Tesla": ("Standard", "Standard", "Premium", "Premium"),
    "Mazda": ("Prime-Line", "Center-Line", "Exclusive-Line", "Homura"),
    "Volvo": ("Core", "Plus", "Ultimate", "R-Design"),
    "MINI": ("Essential", "Classic", "Favoured", "JCW Trim"),
    "Fiat": ("Pop", "Lounge", "Dolcevita", "La Prima"),
    "Dacia": ("Essential", "Expression", "Journey", "Extreme"),
    "Porsche": ("Base", "Base", "Premium", "Premium Plus"),
}

# fmt: off
CATALOG: tuple[CarModel, ...] = (
    # ---------------------------------------------------------------- Volkswagen
    CarModel("Volkswagen", "Polo", "hatchback", 5, 21_000, (2014, 2026), (
        E("1.0 MPI", P, 59), E("1.0 TSI", P, 70), E("1.0 TSI DSG", P, 85))),
    CarModel("Volkswagen", "Golf", "hatchback", 5, 29_000, (2014, 2026), (
        E("1.0 TSI", P, 81), E("1.5 TSI", P, 110), E("2.0 TDI", D, 110),
        E("GTE", PH, 150, range_km=60, since=2015), E("GTI", P, 180))),
    CarModel("Volkswagen", "Golf Variant", "estate", 5, 31_000, (2014, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI", D, 110))),
    CarModel("Volkswagen", "Passat Variant", "estate", 5, 42_000, (2015, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI", D, 110), E("2.0 TDI 4Motion", D, 147, "awd"),
        E("GTE", PH, 160, range_km=55))),
    CarModel("Volkswagen", "Tiguan", "suv", 5, 38_000, (2016, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI", D, 110), E("2.0 TDI 4Motion", D, 140, "awd"))),
    CarModel("Volkswagen", "T-Roc", "suv", 5, 29_000, (2018, 2026), (
        E("1.0 TSI", P, 81), E("1.5 TSI", P, 110), E("2.0 TDI", D, 110))),
    CarModel("Volkswagen", "Touran", "van", 7, 36_000, (2015, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI", D, 110))),
    CarModel("Volkswagen", "Caddy", "van", 5, 30_000, (2016, 2026), (
        E("1.5 TSI", P, 84), E("2.0 TDI", D, 90))),
    CarModel("Volkswagen", "ID.3", "hatchback", 5, 37_000, (2020, 2026), (
        E("Pro", EV, 150, "rwd", 420), E("Pro S", EV, 150, "rwd", 540))),
    CarModel("Volkswagen", "ID.4", "suv", 5, 44_000, (2021, 2026), (
        E("Pro", EV, 150, "rwd", 500), E("GTX", EV, 220, "awd", 480))),
    # ---------------------------------------------------------------------- Audi
    CarModel("Audi", "A3 Sportback", "hatchback", 5, 32_000, (2014, 2026), (
        E("30 TFSI", P, 81), E("35 TFSI", P, 110), E("35 TDI", D, 110),
        E("40 TFSI e", PH, 150, range_km=60, since=2015))),
    CarModel("Audi", "A4 Avant", "estate", 5, 44_000, (2015, 2026), (
        E("35 TFSI", P, 110), E("40 TDI", D, 140), E("45 TFSI quattro", P, 180, "awd"))),
    CarModel("Audi", "A6 Avant", "estate", 5, 58_000, (2014, 2026), (
        E("40 TDI", D, 150), E("45 TFSI quattro", P, 195, "awd"),
        E("50 TDI quattro", D, 210, "awd"))),
    CarModel("Audi", "Q3", "suv", 5, 39_000, (2014, 2026), (
        E("35 TFSI", P, 110), E("35 TDI", D, 110), E("40 TFSI quattro", P, 140, "awd"))),
    CarModel("Audi", "Q5", "suv", 5, 52_000, (2014, 2026), (
        E("40 TDI quattro", D, 150, "awd"), E("45 TFSI quattro", P, 195, "awd"),
        E("50 TFSI e quattro", PH, 220, "awd", 60, since=2019))),
    CarModel("Audi", "Q4 e-tron", "suv", 5, 50_000, (2021, 2026), (
        E("40", EV, 150, "rwd", 510), E("50 quattro", EV, 220, "awd", 480))),
    CarModel("Audi", "TT Coupé", "coupe", 4, 42_000, (2014, 2023), (
        E("40 TFSI", P, 145), E("45 TFSI quattro", P, 180, "awd"))),
    # ----------------------------------------------------------------------- BMW
    CarModel("BMW", "1 Series", "hatchback", 5, 33_000, (2014, 2026), (
        E("118i", P, 100), E("118d", D, 110), E("120d xDrive", D, 140, "awd"))),
    CarModel("BMW", "2 Series Coupé", "coupe", 4, 41_000, (2014, 2026), (
        E("220i", P, 135, "rwd"), E("M240i xDrive", P, 275, "awd"))),
    CarModel("BMW", "3 Series", "sedan", 5, 46_000, (2014, 2026), (
        E("318i", P, 115, "rwd"), E("320d", D, 140, "rwd"),
        E("330e", PH, 215, "rwd", 58, since=2016), E("330i xDrive", P, 190, "awd"))),
    CarModel("BMW", "3 Series Touring", "estate", 5, 48_000, (2014, 2026), (
        E("320i", P, 135, "rwd"), E("320d xDrive", D, 140, "awd"))),
    CarModel("BMW", "5 Series Touring", "estate", 5, 62_000, (2014, 2026), (
        E("520d", D, 145, "rwd"), E("530d xDrive", D, 210, "awd"))),
    CarModel("BMW", "X1", "suv", 5, 42_000, (2014, 2026), (
        E("sDrive18i", P, 100), E("xDrive20d", D, 140, "awd"),
        E("xDrive25e", PH, 162, "awd", 50, since=2020))),
    CarModel("BMW", "X3", "suv", 5, 55_000, (2014, 2026), (
        E("xDrive20d", D, 140, "awd"), E("xDrive30i", P, 185, "awd"))),
    CarModel("BMW", "i3", "hatchback", 4, 39_000, (2014, 2022), (
        E("120 Ah", EV, 125, "rwd", 300),)),
    CarModel("BMW", "i4", "sedan", 5, 58_000, (2022, 2026), (
        E("eDrive40", EV, 250, "rwd", 590),)),
    # ------------------------------------------------------------- Mercedes-Benz
    CarModel("Mercedes-Benz", "A-Class", "hatchback", 5, 34_000, (2014, 2026), (
        E("A 180", P, 100), E("A 200", P, 120), E("A 180 d", D, 85),
        E("A 250 e", PH, 160, range_km=65, since=2020))),
    CarModel("Mercedes-Benz", "C-Class", "sedan", 5, 47_000, (2014, 2026), (
        E("C 180", P, 115, "rwd"), E("C 220 d", D, 143, "rwd"),
        E("C 300 e", PH, 230, "rwd", 100, since=2021))),
    CarModel("Mercedes-Benz", "C-Class Estate", "estate", 5, 49_000, (2014, 2026), (
        E("C 200", P, 150, "rwd"), E("C 220 d 4MATIC", D, 147, "awd"))),
    CarModel("Mercedes-Benz", "E-Class Estate", "estate", 5, 63_000, (2014, 2026), (
        E("E 220 d", D, 143, "rwd"), E("E 300 de", PH, 225, "rwd", 50, since=2019))),
    CarModel("Mercedes-Benz", "GLA", "suv", 5, 41_000, (2014, 2026), (
        E("GLA 200", P, 120), E("GLA 220 d 4MATIC", D, 140, "awd"))),
    CarModel("Mercedes-Benz", "GLC", "suv", 5, 56_000, (2016, 2026), (
        E("GLC 220 d 4MATIC", D, 143, "awd"), E("GLC 300 4MATIC", P, 190, "awd"))),
    CarModel("Mercedes-Benz", "V-Class", "van", 7, 62_000, (2015, 2026), (
        E("V 220 d", D, 120, "rwd"), E("V 300 d 4MATIC", D, 174, "awd"))),
    CarModel("Mercedes-Benz", "EQA", "suv", 5, 50_000, (2021, 2026), (
        E("EQA 250", EV, 140, "fwd", 430),)),
    # ---------------------------------------------------------------------- Opel
    CarModel("Opel", "Corsa", "hatchback", 5, 20_000, (2014, 2026), (
        E("1.2", P, 55), E("1.2 Turbo", P, 74), E("Electric", EV, 100, "fwd", 340, since=2020))),
    CarModel("Opel", "Astra", "hatchback", 5, 26_000, (2014, 2026), (
        E("1.2 Turbo", P, 81), E("1.5 Diesel", D, 90))),
    CarModel("Opel", "Astra Sports Tourer", "estate", 5, 27_500, (2016, 2026), (
        E("1.2 Turbo", P, 96), E("1.5 Diesel", D, 96))),
    CarModel("Opel", "Mokka", "suv", 5, 27_000, (2021, 2026), (
        E("1.2 Turbo", P, 96), E("Electric", EV, 100, "fwd", 330))),
    # ---------------------------------------------------------------------- Ford
    CarModel("Ford", "Fiesta", "hatchback", 5, 19_000, (2014, 2023), (
        E("1.1", P, 55), E("1.0 EcoBoost", P, 74), E("ST", P, 147, since=2018))),
    CarModel("Ford", "Focus", "hatchback", 5, 27_000, (2014, 2025), (
        E("1.0 EcoBoost", P, 92), E("1.5 EcoBlue", D, 88), E("ST", P, 206, since=2019))),
    CarModel("Ford", "Focus Turnier", "estate", 5, 28_500, (2014, 2025), (
        E("1.0 EcoBoost", P, 92), E("2.0 EcoBlue", D, 110))),
    CarModel("Ford", "Kuga", "suv", 5, 36_000, (2014, 2026), (
        E("1.5 EcoBoost", P, 110), E("2.0 EcoBlue", D, 110),
        E("2.5 PHEV", PH, 165, range_km=56, since=2020))),
    CarModel("Ford", "S-MAX", "van", 7, 43_000, (2015, 2023), (
        E("2.0 EcoBlue", D, 110), E("2.5 FHEV", H, 140, since=2021))),
    # --------------------------------------------------------------------- Skoda
    CarModel("Skoda", "Fabia", "hatchback", 5, 18_500, (2014, 2026), (
        E("1.0 MPI", P, 59), E("1.0 TSI", P, 70))),
    CarModel("Skoda", "Octavia Combi", "estate", 5, 31_000, (2014, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI", D, 110), E("RS 2.0 TSI", P, 180),
        E("iV", PH, 150, range_km=60, since=2020))),
    CarModel("Skoda", "Superb Combi", "estate", 5, 42_000, (2015, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI", D, 110), E("2.0 TDI 4x4", D, 147, "awd"))),
    CarModel("Skoda", "Karoq", "suv", 5, 31_000, (2017, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI", D, 110))),
    CarModel("Skoda", "Kodiaq", "suv", 7, 41_000, (2017, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TDI 4x4", D, 147, "awd"))),
    CarModel("Skoda", "Enyaq", "suv", 5, 46_000, (2021, 2026), (
        E("60", EV, 132, "rwd", 400), E("80", EV, 150, "rwd", 530),
        E("80x", EV, 195, "awd", 500))),
    # ------------------------------------------------------------- SEAT / Cupra
    CarModel("SEAT", "Ibiza", "hatchback", 5, 18_500, (2014, 2026), (
        E("1.0 MPI", P, 59), E("1.0 TSI", P, 81))),
    CarModel("SEAT", "Leon", "hatchback", 5, 26_500, (2014, 2026), (
        E("1.0 TSI", P, 81), E("1.5 TSI", P, 110), E("2.0 TDI", D, 110))),
    CarModel("SEAT", "Ateca", "suv", 5, 30_000, (2016, 2026), (
        E("1.0 TSI", P, 81), E("1.5 TSI", P, 110), E("2.0 TDI 4Drive", D, 110, "awd"))),
    CarModel("Cupra", "Formentor", "suv", 5, 40_000, (2020, 2026), (
        E("1.5 TSI", P, 110), E("2.0 TSI 4Drive", P, 228, "awd"),
        E("e-Hybrid", PH, 150, range_km=55))),
    CarModel("Cupra", "Born", "hatchback", 5, 39_000, (2021, 2026), (
        E("58 kWh", EV, 150, "rwd", 420),)),
    # ------------------------------------------------------------------- Renault
    CarModel("Renault", "Clio", "hatchback", 5, 19_000, (2014, 2026), (
        E("TCe 90", P, 67), E("E-Tech Hybrid", H, 103, since=2020))),
    CarModel("Renault", "Megane", "hatchback", 5, 26_000, (2014, 2023), (
        E("TCe 140", P, 103), E("Blue dCi 115", D, 85))),
    CarModel("Renault", "Captur", "suv", 5, 25_000, (2014, 2026), (
        E("TCe 90", P, 67), E("E-Tech Plug-in", PH, 117, range_km=50, since=2020))),
    CarModel("Renault", "Zoe", "hatchback", 5, 33_000, (2014, 2024), (
        E("R110", EV, 80, "fwd", 390),)),
    # ----------------------------------------------------------- Peugeot / Citroën
    CarModel("Peugeot", "208", "hatchback", 5, 20_500, (2014, 2026), (
        E("PureTech 75", P, 55), E("PureTech 100", P, 74),
        E("e-208", EV, 100, "fwd", 350, since=2020))),
    CarModel("Peugeot", "308", "hatchback", 5, 28_000, (2014, 2026), (
        E("PureTech 130", P, 96), E("BlueHDi 130", D, 96))),
    CarModel("Peugeot", "3008", "suv", 5, 37_000, (2016, 2026), (
        E("PureTech 130", P, 96), E("BlueHDi 130", D, 96),
        E("Hybrid4 300", PH, 221, "awd", 55, since=2020))),
    CarModel("Citroën", "Berlingo", "van", 5, 26_000, (2014, 2026), (
        E("PureTech 110", P, 81), E("BlueHDi 100", D, 75),
        E("ë-Berlingo", EV, 100, "fwd", 280, since=2021))),
    # -------------------------------------------------------------------- Toyota
    CarModel("Toyota", "Yaris", "hatchback", 5, 22_000, (2014, 2026), (
        E("1.0", P, 53), E("1.5 Hybrid", H, 85))),
    CarModel("Toyota", "Corolla", "hatchback", 5, 29_000, (2019, 2026), (
        E("1.8 Hybrid", H, 90), E("2.0 Hybrid", H, 135))),
    CarModel("Toyota", "Corolla Touring Sports", "estate", 5, 30_500, (2019, 2026), (
        E("1.8 Hybrid", H, 90), E("2.0 Hybrid", H, 135))),
    CarModel("Toyota", "C-HR", "suv", 5, 32_000, (2017, 2026), (
        E("1.8 Hybrid", H, 90), E("2.0 Hybrid", H, 135, since=2020))),
    CarModel("Toyota", "RAV4", "suv", 5, 42_000, (2014, 2026), (
        E("2.5 Hybrid", H, 160), E("2.5 Hybrid AWD-i", H, 163, "awd"),
        E("Plug-in Hybrid", PH, 225, "awd", 75, since=2020))),
    # ------------------------------------------------------------- Hyundai / Kia
    CarModel("Hyundai", "i20", "hatchback", 5, 19_500, (2014, 2026), (
        E("1.2", P, 62), E("1.0 T-GDI", P, 74))),
    CarModel("Hyundai", "i30", "hatchback", 5, 25_000, (2014, 2026), (
        E("1.0 T-GDI", P, 88), E("1.6 CRDi", D, 85), E("N Performance", P, 206, since=2018))),
    CarModel("Hyundai", "Tucson", "suv", 5, 35_000, (2015, 2026), (
        E("1.6 T-GDI", P, 110), E("1.6 CRDi", D, 100),
        E("1.6 T-GDI Hybrid", H, 169, since=2021),
        E("Plug-in Hybrid 4WD", PH, 195, "awd", 60, since=2021))),
    CarModel("Hyundai", "Kona", "suv", 5, 26_000, (2017, 2026), (
        E("1.0 T-GDI", P, 88), E("Hybrid", H, 104, since=2019),
        E("Elektro", EV, 150, "fwd", 480, since=2018))),
    CarModel("Hyundai", "IONIQ 5", "suv", 5, 48_000, (2021, 2026), (
        E("58 kWh", EV, 125, "rwd", 380), E("77 kWh AWD", EV, 239, "awd", 480))),
    CarModel("Kia", "Ceed", "hatchback", 5, 24_500, (2014, 2026), (
        E("1.0 T-GDI", P, 88), E("1.5 T-GDI", P, 118), E("1.6 CRDi", D, 100))),
    CarModel("Kia", "Sportage", "suv", 5, 35_000, (2014, 2026), (
        E("1.6 T-GDI", P, 110), E("1.6 CRDi", D, 100), E("1.6 T-GDI Hybrid", H, 169, since=2022))),
    CarModel("Kia", "Niro", "suv", 5, 33_000, (2017, 2026), (
        E("Hybrid", H, 104), E("Plug-in Hybrid", PH, 104, range_km=60),
        E("EV", EV, 150, "fwd", 455, since=2019))),
    CarModel("Kia", "EV6", "suv", 5, 50_000, (2021, 2026), (
        E("RWD", EV, 168, "rwd", 528), E("AWD", EV, 239, "awd", 506))),
    # --------------------------------------------------------------------- Tesla
    CarModel("Tesla", "Model 3", "sedan", 5, 46_000, (2019, 2026), (
        E("RWD", EV, 208, "rwd", 510), E("Long Range AWD", EV, 324, "awd", 630),
        E("Performance", EV, 393, "awd", 550))),
    CarModel("Tesla", "Model Y", "suv", 5, 50_000, (2021, 2026), (
        E("RWD", EV, 220, "rwd", 455), E("Long Range AWD", EV, 378, "awd", 530))),
    # --------------------------------------------------------------------- Mazda
    CarModel("Mazda", "Mazda3", "hatchback", 5, 27_000, (2014, 2026), (
        E("Skyactiv-G", P, 90), E("Skyactiv-X", P, 137, since=2019))),
    CarModel("Mazda", "CX-5", "suv", 5, 34_000, (2014, 2026), (
        E("Skyactiv-G", P, 121), E("Skyactiv-D AWD", D, 135, "awd"))),
    CarModel("Mazda", "MX-5", "convertible", 2, 33_000, (2015, 2026), (
        E("1.5 Skyactiv-G", P, 97, "rwd"), E("2.0 Skyactiv-G", P, 135, "rwd"))),
    # --------------------------------------------------------------------- Volvo
    CarModel("Volvo", "V60", "estate", 5, 47_000, (2014, 2026), (
        E("B4", P, 145), E("D4", D, 140), E("T6 Recharge", PH, 257, "awd", 55, since=2019))),
    CarModel("Volvo", "XC40", "suv", 5, 41_000, (2018, 2026), (
        E("T3", P, 120), E("D4 AWD", D, 140, "awd"),
        E("Recharge Pure Electric", EV, 170, "fwd", 420, since=2021))),
    CarModel("Volvo", "XC60", "suv", 5, 56_000, (2014, 2026), (
        E("B4 Diesel AWD", D, 145, "awd"), E("T6 Recharge", PH, 257, "awd", 55, since=2018))),
    # ------------------------------------------------------- MINI / Fiat / Dacia
    CarModel("MINI", "Cooper", "hatchback", 4, 27_000, (2014, 2026), (
        E("One", P, 75), E("Cooper", P, 100), E("Cooper S", P, 131),
        E("Cooper SE", EV, 135, "fwd", 230, since=2020)), doors=3),
    CarModel("MINI", "Cabrio", "convertible", 4, 31_000, (2016, 2026), (
        E("Cooper", P, 100), E("Cooper S", P, 131))),
    CarModel("Fiat", "500", "hatchback", 4, 17_500, (2014, 2026), (
        E("1.2", P, 51), E("1.0 GSE", P, 51, since=2020),
        E("500e", EV, 87, "fwd", 320, since=2021)), doors=3),
    CarModel("Dacia", "Sandero", "hatchback", 5, 13_500, (2014, 2026), (
        E("SCe 65", P, 49), E("TCe 90", P, 67))),
    CarModel("Dacia", "Duster", "suv", 5, 19_500, (2014, 2026), (
        E("TCe 130", P, 96), E("Blue dCi 115", D, 85), E("Blue dCi 115 4x4", D, 85, "awd"))),
    # ------------------------------------------------------------------- Porsche
    CarModel("Porsche", "Macan", "suv", 5, 68_000, (2014, 2026), (
        E("2.0", P, 195, "awd"), E("S", P, 280, "awd"))),
)
# fmt: on

CITIES: tuple[str, ...] = (
    "Munich", "Berlin", "Hamburg", "Cologne", "Frankfurt", "Stuttgart", "Dusseldorf",
    "Leipzig", "Dortmund", "Essen", "Bremen", "Dresden", "Hanover", "Nuremberg",
    "Augsburg", "Regensburg", "Ingolstadt", "Freiburg", "Karlsruhe", "Mannheim",
)  # fmt: skip

DEALER_SURNAMES: tuple[str, ...] = (
    "Brandt", "Hoffmann", "Keller", "Lindner", "Vogel", "Seidel", "Kraus", "Lorenz",
    "Baumann", "Ziegler", "Albrecht", "Winter", "Sommer", "Haas", "Graf", "Engel",
)  # fmt: skip

# (colour, relative frequency)
COLORS: tuple[tuple[str, int], ...] = (
    ("black", 22), ("grey", 22), ("white", 18), ("silver", 12), ("blue", 12),
    ("red", 7), ("green", 3), ("brown", 2), ("orange", 1), ("yellow", 1),
)  # fmt: skip
