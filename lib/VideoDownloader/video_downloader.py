import logging
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
import undetected_chromedriver as uc
import os
import requests
from urllib.parse import urlparse
import re
from datetime import datetime, timedelta
from moviepy import VideoFileClip
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
import random
from tqdm import tqdm
from sqlalchemy.exc import IntegrityError
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
import shutil
from pathlib import Path
from ..DatabaseOperator import insert_db

# User-Agent and Referer headers for web scraping
HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://webpro.twse.com.tw/"
}

class VideoDownloader:
    def __init__(self, base_css_selector, download_path):
        self.base_css_selector = base_css_selector
        self.download_path = download_path
        self.mp4_path = os.path.join(download_path, 'mp4')
        self.mp3_path = os.path.join(download_path, 'mp3')
        self.temp_path = os.path.join(download_path, 'temp')
        # Ensure the directory exists
        os.makedirs(self.mp4_path, exist_ok=True)
        os.makedirs(self.mp3_path, exist_ok=True)
        os.makedirs(self.temp_path, exist_ok=True)
        self.date = datetime.now().date()
        self.setup_logging()
        self.session = self._create_robust_session()

    def setup_logging(self):
        # Set up logging to both console and file
        self.logger = logging.getLogger('VideoDownloader')
        self.logger.setLevel(logging.DEBUG)

        # Create handlers for console and file
        ch = logging.StreamHandler()
        ch.setLevel(logging.INFO)
        fh = logging.FileHandler('log/log.log', encoding='utf-8', mode='a')
        fh.setLevel(logging.DEBUG)

        # Define log message format
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
        ch.setFormatter(formatter)
        fh.setFormatter(formatter)

        # Add handlers to the logger
        self.logger.addHandler(ch)
        self.logger.addHandler(fh)

    def setup_driver(self):
        # Set up Selenium WebDriver with options
        options = Options()
        options.add_argument("--headless")
        options.add_argument("--ignore-certificate-errors")
        options.add_argument("--ignore-ssl-errors")
        options.add_argument('--disable-blink-features=AutomationControlled')
        return uc.Chrome(use_subprocess=True, options=options)

    def _create_robust_session(self):
        """建立一個具有重試機制的requests session"""
        session = requests.Session()
        
        # 設定重試策略
        retry_strategy = Retry(
            total=3,  # 總重試次數
            backoff_factor=1,  # 重試間隔時間
            status_forcelist=[429, 500, 502, 503, 504],  # 需要重試的HTTP狀態碼
        )
        
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.headers.update(HEADERS)
        
        return session

    def _download_with_resume(self, url, save_path, max_retries=3, chunk_size=8192):
        """支援斷點續傳的下載函數"""
        session = self._create_robust_session()
        
        for attempt in range(max_retries):
            try:
                # 檢查檔案是否已存在，如果存在則從中斷處繼續
                resume_header = {}
                if os.path.exists(save_path):
                    first_byte = os.path.getsize(save_path)
                    resume_header['Range'] = f'bytes={first_byte}-'
                else:
                    first_byte = 0
                
                response = session.get(url, headers=resume_header, stream=True, timeout=30, verify=False)
                response.raise_for_status()
                
                # 檢查是否支援範圍請求
                if first_byte > 0 and response.status_code != 206:
                    # 如果伺服器不支援範圍請求，重新下載整個檔案
                    first_byte = 0
                    response = session.get(url, stream=True, timeout=30, verify=False)
                    response.raise_for_status()
                
                mode = 'ab' if first_byte > 0 else 'wb'
                
                with open(save_path, mode) as f:
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        if chunk:
                            f.write(chunk)
                
                return save_path
                
            except (requests.exceptions.RequestException, 
                    requests.exceptions.ChunkedEncodingError,
                    requests.exceptions.ConnectionError) as e:
                logging.warning(f"下載 {url} 時發生錯誤 (嘗試 {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(random.uniform(2, 5))  # 等待後重試
                    continue
                else:
                    raise Exception(f"下載失敗，已達最大重試次數: {e}")

    def _get_total_pages(self, driver):
        number_element = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, f'{self.base_css_selector} div.pagination_pagination__QiI6B > ul > li:nth-child(8) > button'))
        )
        total_pages = int(number_element.text)
        return total_pages

    def _build_m3u8_url(self, video_id, code1, code2):
        # Construct the m3u8 URL from the video ID and special codes
        return f"https://wowza.twse.com.tw/vod/_definst_/{code1}/{code2}/{video_id}/{video_id}_ATM.mp4"
    
    def _get_special_id(self, url):
        # Get the special id from playlist m3u8 file
        try:
            response = self.session.get(url, timeout=30, verify=False)
            response.raise_for_status()
            content = response.text
            # Use regex to find the special id in the m3u8 content
            match = re.search(r'(chunklist_w\d+\.m3u8)', content)
            if match:
                return match.group(1)
            else:            
                raise ValueError("Special ID not found in the m3u8 content.")
        except Exception as e:
            raise Exception(f"獲取特殊ID時發生錯誤: {e}")

    def _download_m3u8(self, url, filename):
        # Download the m3u8 file and return its content
        try:
            response = self.session.get(url, timeout=30, verify=False)
            response.raise_for_status()
            with open(os.path.join(self.temp_path, f'{filename}.m3u8'), 'wb') as f:
                f.write(response.content)
        except Exception as e:
            raise Exception(f"下載m3u8檔案時發生錯誤: {e}")
    
    def _download_ts(self, url, save_path):
        """改進的TS檔案下載函數"""
        time.sleep(random.uniform(0.4, 1.0))
        if os.path.exists(save_path):
            return save_path  # already downloaded
        
        try:
            return self._download_with_resume(url, save_path)
        except Exception as e:
            raise Exception(f"Failed to download {url}: {e}")

    def _batch_download(self, ts_urls, max_workers=3):
        """降低併發數量以減少連線問題"""
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = []
            ts_files = []
            for i, url in enumerate(ts_urls):
                filename = os.path.join(self.temp_path, f"part_{i}.ts")
                ts_files.append(f"part_{i}.ts")
                futures.append(executor.submit(self._download_ts, url, filename))

            successful_downloads = []
            for i, f in enumerate(tqdm(as_completed(futures), total=len(futures), desc="下載影片片段")):
                try:
                    result = f.result()
                    successful_downloads.append(ts_files[i])
                except Exception as e:
                    self.logger.error(f"下載片段 {i} 失敗: {e}")
        
        return successful_downloads

    def _extract_links_from_m3u8(self, m3u8_file):
        # Extract video segment links from the m3u8 file
        with open(m3u8_file, 'r') as f:
            content = f.read()
        # Use regex to find all links in the m3u8 file
        links = re.findall(r'(media_[^?#\s]+\.ts)', content)
        return links

    def _get_href(self, prop):
        return {
            'date': datetime.strptime(prop[0].text.strip(), "%Y/%m/%d").date(),
            'activity': prop[1].text.strip().replace('--', '_').replace('.', ''),
            'stock_id': prop[2].text.strip(),
            'company': prop[3].text.strip(),
            'category': prop[4].text.strip(),
            'video_name': prop[5].find_element(By.CSS_SELECTOR, 'a').get_attribute('title').strip().replace('--', '_').replace('.', '') if prop[5].find_elements(By.CSS_SELECTOR, 'a') else None,
            'video_link': prop[5].find_element(By.CSS_SELECTOR, 'a').get_attribute('href') if prop[5].find_elements(By.CSS_SELECTOR, 'a') else None
        }

    def clear_temp_files(self, mode: int=0):
        # Clear temporary files in the temp directory
        self.logger.info("clearing temporary files...")
        file = Path(self.temp_path)
        mp4_file = Path(self.mp4_path)
        match mode:
            case 0:
                # Clear all files
                try:
                    shutil.rmtree(file)
                    shutil.rmtree(mp4_file)
                except Exception as e:
                    self.logger.error(f"清理暫存檔案時發生錯誤: {e}")
            case 1:
                # Clear only temp folder
                try:
                    shutil.rmtree(file)
                except Exception as e:
                    self.logger.error(f"清理暫存檔案時發生錯誤: {e}")
            case 2:
                # Clear only mp4 folder
                try:
                    shutil.rmtree(mp4_file)
                except Exception as e:
                    self.logger.error(f"清理暫存檔案時發生錯誤: {e}")
            case _:
                self.logger.error("Invalid mode for clearing files.")
                return

    def download_videos_mops(self, url, start_page, end_page):
        # build necessary folders
        os.makedirs(self.mp4_path, exist_ok=True)
        os.makedirs(self.mp3_path, exist_ok=True)
        os.makedirs(self.temp_path, exist_ok=True)
        # Download videos from the specified page range
        with self.setup_driver() as driver:
            driver.get(url)
            total_pages = self._get_total_pages(driver)
            self.logger.info(f"Total Pages: {total_pages}")
            # Set default start and end pages if not provided
            start_page = start_page or 1
            end_page = end_page or total_pages

            self.logger.info(f"Start downloading videos from page {start_page} to {end_page}")

            for page in range(start_page, end_page + 1):
                driver.get(f"{url}&pageNumber={page}")
                time.sleep(1)
                self.logger.info(f"Processing page {page}/{end_page}")
                video_list = WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, f"{self.base_css_selector} div.listblock.wrap > table"))
                )
                data = []
                for item in video_list.find_elements(By.XPATH, './tbody/tr'):
                    properties = item.find_elements(By.XPATH, './td')
                    href = self._get_href(properties)
                    data.append(href)
                
                for idx, href in enumerate(data):
                    # Go to the target video page and download the video
                    driver.get(href['video_link'])
                    time.sleep(1)
                    try:
                        video_element = WebDriverWait(driver, 10).until(
                            EC.presence_of_element_located((By.CSS_SELECTOR, 'body > div.container > section > div:nth-child(1) > div.videoframe.detail > div > video'))
                        )
                        mp4_url = video_element.get_attribute('src')
                        if not mp4_url:
                            self.logger.warning(f"Can't find the url of {href['video_name']}")
                            raise ValueError("No video URL found")
                        
                        self.logger.info(f"Video URL: {mp4_url}")
                        # Check if upload date is within one week of current date
                        if href['date'] < self.date - timedelta(days=2):
                            self.logger.info(f"Skip Video: {href['video_name']} (The upload date: {href['date']} have passed a week)")
                            raise ValueError("Old video, skip")
                        # Download the video using the improved method
                        file_path = os.path.join(self.mp4_path, f"{href['video_name']}.mp4")
                        self._download_with_resume(mp4_url, file_path)
                        self.logger.info(f"Video {href['video_name']} downloaded successfully.")
                        # Convert the video to mp3 using moviepy
                        with VideoFileClip(file_path) as video:
                            audio = video.audio
                            audio.write_audiofile(os.path.join(self.mp3_path, f"{href['video_name']}.mp3"))
                        self.logger.info(f"Video {href['video_name']} converted to mp3 successfully.")

                        self.logger.info(f"Video {href['video_name']} from page {page} No.{idx+1} downloaded successfully.")

                        # Insert video metadata into the database
                        try:
                            insert_db(href['video_name'], href['company'], href['date'], self.date)
                            self.logger.info(f"{href['video_name']} data inserted into database.")
                        except IntegrityError as e:
                            self.logger.error(f"重複資料: {e.orig}")
                        except Exception as e:
                            self.logger.error(e)

                        time.sleep(2)
                    except Exception as e:
                        self.logger.error(e)
                        time.sleep(2)
                        continue
                self.logger.info(f"Finished processing page {page}.")

            # Clean up temporary files
            self.clear_temp_files(mode=0)
            self.logger.info("影片下載程序成功完成。")

    def download_videos(self, url, start_page, end_page):
        # build necessary folders
        os.makedirs(self.mp4_path, exist_ok=True)
        os.makedirs(self.mp3_path, exist_ok=True)
        os.makedirs(self.temp_path, exist_ok=True)
        # Download videos from the specified page range
        with self.setup_driver() as driver:
            driver.get(url)
            total_pages = self._get_total_pages(driver)
            self.logger.info(f"Total Pages: {total_pages}")

            # Set default start and end pages if not provided
            start_page = start_page or 1
            end_page = end_page or total_pages

            self.logger.info(f"Start downloading videos from page {start_page} to {end_page}")

            for page in range(start_page, end_page + 1):
                driver.get(f"{url}&pageNumber={page}")
                time.sleep(1)
                self.logger.info(f"Processing page {page}/{end_page}")

                video_list = WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, f"{self.base_css_selector} div.listblock.wrap > table"))
                )
                data = []
                for item in video_list.find_elements(By.XPATH, './tbody/tr'):
                    properties = item.find_elements(By.XPATH, './td')
                    href = self._get_href(properties)
                    data.append(href)

                for idx, href in enumerate(data):
                    # Check if upload date is within one week of current date
                    if href['date'] < self.date - timedelta(days=2):
                        self.logger.info(f"Skip Video: {href['video_name']} (The upload date: {href['date']} have passed a week)")
                        raise ValueError("Old video, skip")
                    
                    # Go to the target video page and download the video
                    driver.get(href['video_link'])
                    time.sleep(1)
                    try:
                        # Get ID from URL
                        parsed = urlparse(href['video_link'])
                        path_parts = parsed.path.split('/')
                        video_id = path_parts[-2]
                        
                        # Get special code from the end of ID
                        code = (video_id.split('-')[-1][:2], video_id.split('-')[-1][2:])

                        # reconstruct a link to get id of video list
                        m3u8_base_url = self._build_m3u8_url(video_id, *code)
                        special_id = self._get_special_id(f"{m3u8_base_url}/playlist.m3u8")

                        # reconstruct a link to get m3u8 file
                        m3u8_url = f"{m3u8_base_url}/{special_id}"
                        self._download_m3u8(m3u8_url, href['video_name'])

                        # Get video segment from the links inside the m3u8 file
                        self.logger.info(f"Downloading segments from {href['video_name']}...")
                        links = [f"{m3u8_base_url}/{link}" for link in self._extract_links_from_m3u8(os.path.join(self.temp_path, f'{href["video_name"]}.m3u8'))]
                        ts_files = self._batch_download(links)

                        # Merge all the video segment and store it as mp4 file
                        self.logger.info(f"Merging segments for {href['video_name']}...")
                        file_path = os.path.join(self.mp4_path, f"{href['video_name']}.mp4")
                        if ts_files:        
                            list_path = os.path.join(self.temp_path, "concat_list.txt")
                            with open(list_path, 'w') as f:
                                for ts_path in ts_files :
                                    f.write(f"file '{ts_path}'\n")

                            command = [
                                'ffmpeg', '-f', 'concat', '-safe', '0',
                                '-i', list_path,
                                '-c', 'copy', file_path
                            ]
                            subprocess.run(command)
                        
                        # Convert the video to mp3 using moviepy
                        with VideoFileClip(file_path) as video:
                            audio = video.audio
                            audio.write_audiofile(os.path.join(self.mp3_path, f"{href['video_name']}.mp3")) 
                        self.logger.info(f"Video {href['video_name']} converted to mp3 successfully.")
                        self.logger.info(f"Video {href['video_name']} from page {page} No.{idx+1} downloaded successfully.")

                        # Insert video metadata into the database
                        try:
                            insert_db(href['video_name'], href['company'], href['date'], self.date)
                            self.logger.info(f"{href['video_name']} data inserted into database.")
                        except IntegrityError as e:
                            self.logger.error(f"重複資料: {e.orig}")
                        except Exception as e:            
                            self.logger.error(e)

                        # Clean up temporary files
                        for file in os.listdir(self.temp_path):
                            file_path = os.path.join(self.temp_path, file)
                            if os.path.isfile(file_path):
                                os.remove(file_path)

                        time.sleep(2)
                    except Exception as e:
                        self.logger.error(e)
                        time.sleep(2)
                        continue

            # Clean up temporary files
            self.clear_temp_files(mode=0)
            self.logger.info("影片下載程序成功完成。")