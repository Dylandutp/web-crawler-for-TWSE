# Web Crawler for TWSE
## Introduction
This project is mainly designed for getting videos of Investor Conference from [TWSE台灣證券交易所](https://webpro.twse.com.tw/WebPortal/vod/101/?categoryId=101&viewType=list).  
The videos will be stored as mp3 format in local storage devices, in order to reduce the storage space requirment.  
At the same time, this project will automatically upload the **Comapny name**, **Video's upload date**, and **Video name** to target database for further management.
## Functions
- Auto download videos and store in local device
- Recording data of videos in database
## How to use
1. Install requirements packages by using following command:  
`pip install -r requirements.txt`
2. Run **app.py** through `python app.py` command  
## Example Output
- Website Page
![Example website](https://github.com/Dylandutp/web-crawler-for-TWSE/blob/main/resource/example_website.png)
- Example Output (executing screen)
![Example Output](https://github.com/Dylandutp/web-crawler-for-TWSE/blob/main/resource/example_output.png)
- Example Output (Local storage device)
![Example result](https://github.com/Dylandutp/web-crawler-for-TWSE/blob/main/resource/example.png)
