import argparse
from lib.VideoDownloader import VideoDownloader

def main():
    parser = argparse.ArgumentParser(description='從指定頁面下載影片。')
    parser.add_argument('start_page', type=int, nargs='?', default=None, help='起始頁面編號')
    parser.add_argument('end_page', type=int, nargs='?', default=None, help='結束頁面編號')
    args = parser.parse_args()

    base_css_selector = 'body > div.container > section > div.row.flex.flex-1.flex-column > div.row.flex.flex-column >'
    download_path = './downloads'

    downloader = VideoDownloader(base_css_selector, download_path)
    # Download videos from MOPS page
    url = 'https://webpro.twse.com.tw/WebPortal/vod/101/?categoryId=148&viewType=list'
    downloader.download_videos_mops(url, args.start_page, args.end_page)

    # Download videos from the 法人說明會 page
    url = 'https://webpro.twse.com.tw/WebPortal/vod/101/?categoryId=101&viewType=list'
    downloader.download_videos(url, args.start_page, args.end_page)

if __name__ == "__main__":
    main()