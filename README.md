
# HANOI AIR QUALITY PREDICTION

## 1. Giới thiệu đề tài

Ứng dụng các mô hình học máy trong dự đoán
chất lượng không khí tại thành phố Hà Nội.

Dự án hướng đến xây dựng một website hỗ trợ:
- Theo dõi chất lượng không khí tại Hà Nội.
- Thu thập dữ liệu quan trắc từ OpenAQ API.
- Phân tích dữ liệu môi trường.
- Dự đoán nồng độ PM2.5 bằng Machine Learning.
- So sánh hiệu quả của các mô hình học máy.

## 2. Công nghệ sử dụng

- Python
- Flask
- Pandas
- NumPy
- Scikit-learn
- OpenAQ API
- HTML, CSS, JavaScript

## 3. Cấu trúc dự án

- backend: Xử lý dữ liệu và xây dựng API.
- frontend: Giao diện website.
- data: Lưu trữ dữ liệu.
- notebooks: Phân tích và thử nghiệm mô hình.

## 4. Cài đặt dự án

### Bước 1: Clone repository

git clone LINK_GITHUB

### Bước 2: Tạo môi trường ảo

python -m venv venv

### Bước 3: Kích hoạt môi trường

Windows:

venv\Scripts\activate

### Bước 4: Cài thư viện

pip install -r requirements.txt

### Bước 5: Cấu hình API Key

Tạo file .env từ .env.example.

Điền OpenAQ API Key vào file .env.

### Bước 6: Chạy chương trình kiểm tra

python backend/test_api.py

## 5. Thành viên thực hiện

- Thành viên 1
- Thành viên 2

## 6. Trạng thái dự án

Đang trong giai đoạn khởi tạo và
thu thập dữ liệu.
