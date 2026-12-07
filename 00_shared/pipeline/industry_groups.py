"""Map source industry and sub-industry labels to the GICS industry-group level."""

import re

# Keep the groups at a single level (GICS Level 2, 25 industry groups) so, for example,
# application software and systems software cannot independently use the same 15% policy allowance.
GROUPS = {
    "Energy": "Coal & Consumable Fuels;Energy Equipment & Services;Integrated Oil & Gas;Oil & Gas Drilling;Oil & Gas Equipment & Services;Oil & Gas Exploration & Production;Oil & Gas Refining & Marketing;Oil & Gas Storage & Transportation;Oil, Gas & Consumable Fuels",
    "Materials": "Aluminum;Chemicals;Commodity Chemicals;Construction Materials;Containers & Packaging;Copper;Diversified Chemicals;Diversified Metals & Mining;Fertilizers & Agricultural Chemicals;Forest Products;Gold;Industrial Gases;Metal, Glass & Plastic Containers;Metals & Mining;Paper & Forest Products;Paper & Plastic Packaging Products & Materials;Paper Products;Precious Metals & Minerals;Silver;Specialty Chemicals;Steel",
    "Capital Goods": "Aerospace & Defense;Agricultural & Farm Machinery;Building Products;Construction & Engineering;Construction Machinery & Heavy Transportation Equipment;Electrical Components & Equipment;Electrical Equipment;Heavy Electrical Equipment;Industrial Conglomerates;Industrial Machinery & Supplies & Components;Machinery;Trading Companies & Distributors",
    "Commercial & Professional Services": "Commercial Printing;Commercial Services & Supplies;Diversified Support Services;Environmental & Facilities Services;Human Resource & Employment Services;Office Services & Supplies;Professional Services;Research & Consulting Services;Security & Alarm Services",
    "Transportation": "Air Freight & Logistics;Airlines;Airport Services;Cargo Ground Transportation;Ground Transportation;Highways & Railtracks;Marine Ports & Services;Marine Transportation;Passenger Airlines;Passenger Ground Transportation;Rail Transportation;Transportation Infrastructure",
    "Automobiles & Components": "Auto Components;Automobile Components;Automobile Manufacturers;Automobiles;Automotive Parts & Equipment;Motorcycle Manufacturers;Tires & Rubber",
    "Consumer Durables & Apparel": "Apparel, Accessories & Luxury Goods;Consumer Electronics;Footwear;Home Furnishings;Homebuilding;Household Appliances;Household Durables;Housewares & Specialties;Leisure Products;Textiles;Textiles, Apparel & Luxury Goods",
    "Consumer Services": "Casinos & Gaming;Diversified Consumer Services;Education Services;Hotels, Resorts & Cruise Lines;Hotels, Restaurants & Leisure;Leisure Facilities;Restaurants;Specialized Consumer Services",
    "Consumer Discretionary Distribution & Retail": "Apparel Retail;Automotive Retail;Broadline Retail;Computer & Electronics Retail;Distributors;Home Improvement Retail;Homefurnishing Retail;Other Specialty Retail;Specialty Retail",
    "Consumer Staples Distribution & Retail": "Consumer Staples Merchandise Retail;Drug Retail;Food Distributors;Food Retail",
    "Food, Beverage & Tobacco": "Agricultural Products & Services;Beverages;Brewers;Distillers & Vintners;Food Products;Packaged Foods & Meats;Soft Drinks & Non-alcoholic Beverages;Tobacco",
    "Household & Personal Products": "Household Products;Personal Care Products",
    "Health Care Equipment & Services": "Health Care Distributors;Health Care Equipment;Health Care Equipment & Supplies;Health Care Facilities;Health Care Providers & Services;Health Care Services;Health Care Supplies;Health Care Technology;Managed Health Care",
    "Pharmaceuticals, Biotechnology & Life Sciences": "Biotechnology;Life Sciences Tools & Services;Pharmaceuticals",
    "Banks": "Diversified Banks;Regional Banks",
    "Financial Services": "Asset Management & Custody Banks;Capital Markets;Commercial & Residential Mortgage Finance;Consumer Finance;Data Processing & Outsourced Services;Diversified Capital Markets;Diversified Financial Services;Financial Exchanges & Data;Investment Banking & Brokerage;Mortgage Real Estate Investment Trusts (REITs);Mortgage REITs;Multi-Sector Holdings;Specialized Finance;Transaction & Payment Processing Services",
    "Insurance": "Insurance Brokers;Life & Health Insurance;Multi-line Insurance;Property & Casualty Insurance;Reinsurance",
    "Software & Services": "Application Software;IT Consulting & Other Services;IT Services;Internet Services & Infrastructure;Software;Systems Software",
    "Technology Hardware & Equipment": "Communications Equipment;Electronic Components;Electronic Equipment & Instruments;Electronic Equipment, Instruments & Components;Electronic Manufacturing Services;Technology Distributors;Technology Hardware, Storage & Peripherals",
    "Semiconductors & Semiconductor Equipment": "Semiconductor Materials & Equipment;Semiconductors",
    "Telecommunication Services": "Alternative Carriers;Diversified Telecommunication Services;Integrated Telecommunication Services;Wireless Telecommunication Services;Telecommunications",
    "Media & Entertainment": "Advertising;Broadcasting;Cable & Satellite;Entertainment;Interactive Home Entertainment;Interactive Media & Services;Media;Movies & Entertainment;Publishing",
    "Utilities": "Electric Utilities;Gas Utilities;Independent Power and Renewable Electricity Producers;Independent Power Producers & Energy Traders;Multi-Utilities;Renewable Electricity;Water Utilities",
    "Equity REITs": "Data Center REITs;Diversified REITs;Health Care REITs;Hotel & Resort REITs;Industrial REITs;Multi-Family Residential REITs;Office REITs;Other Specialized REITs;Residential REITs;Retail REITs;Self-Storage REITs;Single-Family Residential REITs;Specialized REITs;Telecom Tower REITs;Timber REITs",
    "Real Estate Management & Development": "Diversified Real Estate Activities;Real Estate Development;Real Estate Operating Companies;Real Estate Services",
}


def _norm(text):
    return re.sub(r"[^A-Z0-9]+", " ", str(text).strip().upper()).strip()


REFERENCE = {
    _norm(name): group.upper()
    for group, values in GROUPS.items()
    for name in [group, *values.split(";")]
}


def group_label(value):
    return REFERENCE.get(_norm(value), "")
