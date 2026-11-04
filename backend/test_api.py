
import requests
from pathlib import Path
from dotenv import load_dotenv
import os

# ==========================================
# 1. DOC API KEY TU FILE .ENV
# ==========================================

ROOT_DIR = Path(__file__).resolve().parents[1]

load_dotenv(ROOT_DIR / ".env")

API_KEY = os.getenv("OPENAQ_API_KEY")

if not API_KEY:
    raise ValueError(
        "Khong tim thay OPENAQ_API_KEY. "
        "Hay kiem tra file .env!"
    )


# ==========================================
# 2. CAU HINH OPENAQ API
# ==========================================

BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}


# ==========================================
# 3. HAM KIEM TRA KET NOI API
# ==========================================

def test_api():

    print("=" * 55)
    print("HE THONG DU DOAN CHAT LUONG KHONG KHI HA NOI")
    print("=" * 55)

    print("\nDang ket noi den OpenAQ API...")

    url = f"{BASE_URL}/locations"

    params = {
        "bbox": "105.65,20.55,106.05,21.25",
        "limit": 10,
        "page": 1
    }

    try:

        response = requests.get(
            url,
            headers=HEADERS,
            params=params,
            timeout=30
        )

        response.raise_for_status()

        data = response.json()

        stations = data.get("results", [])

        print("\nKET NOI OPENAQ API THANH CONG!")
        print("-" * 55)

        print("HTTP Status:", response.status_code)
        print("So tram tra ve:", len(stations))

        if not stations:
            print(
                "API hoat dong nhung chua tim thay "
                "tram trong pham vi da chon."
            )

        for station in stations:

            coordinates = (
                station.get("coordinates") or {}
            )

            print("\nID tram:", station.get("id"))
            print("Ten tram:", station.get("name"))

            print(
                "Vi do:",
                coordinates.get("latitude")
            )

            print(
                "Kinh do:",
                coordinates.get("longitude")
            )

        print("\nDa hoan thanh kiem tra API!")

    except requests.exceptions.HTTPError:

        print("\nLOI HTTP!")
        print("Status:", response.status_code)
        print("Chi tiet:", response.text)

    except requests.exceptions.RequestException as error:

        print("\nLOI KET NOI:")
        print(error)


# ==========================================
# 4. CHAY CHUONG TRINH
# ==========================================

if __name__ == "__main__":
    test_api()
