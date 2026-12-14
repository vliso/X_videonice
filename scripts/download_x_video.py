#!/usr/bin/env python3
"""下载单条 X/Twitter 视频，命令行参数见 --help。"""
import argparse
import asyncio
import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from handlers.link_handler import LinkHandler


async def download_video(url: str, output_dir: str = None):
    """下载 X 视频"""
    handler = LinkHandler()

    print(f"🔍 正在解析: {url}")
    print("-" * 60)

    # 解析视频信息
    video_info = await handler.parse_x_video(url)

    if not video_info:
        print("❌ 未找到视频，可能是一条纯文字推文")
        return False

    print(f"📹 标题: {video_info.title}")
    print(f"⏱️  时长: {video_info.duration}秒")
    print(f"📐 分辨率: {video_info.width}x{video_info.height}")
    print(f"🔗 直链: {video_info.url}")
    print()

    # 确定输出目录
    output_path = Path(output_dir).expanduser() if output_dir else Path.home() / "Downloads"
    output_path.mkdir(parents=True, exist_ok=True)

    # 生成文件名（清理特殊字符并限制长度，避免超过文件系统 255 字节上限）
    safe_title = "".join(c for c in video_info.title if c.isalnum() or c in (' ', '-', '_')).strip()[:80]
    if not safe_title:
        safe_title = "twitter_video"

    filename = f"{safe_title}.mp4"
    full_path = output_path / filename

    # 检查文件是否已存在
    if full_path.exists():
        response = input(f"⚠️  文件已存在: {full_path}\n是否覆盖? (y/N): ")
        if response.lower() != 'y':
            print("❌ 取消下载")
            return False

    # 下载视频
    print(f"📥 正在下载到: {full_path}")
    print()

    try:
        actual_file = await handler.download_video(url, full_path)
        if not actual_file:
            print("❌ 未找到下载完成的视频文件")
            return False
        print(f"✅ 下载完成，文件位置为 {actual_file}")
        print(f"📊 文件大小为 {actual_file.stat().st_size / (1024 * 1024):.2f} MB")
        return True
    except Exception as e:
        print(f"❌ 下载失败: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="下载 X/Twitter 视频到本地",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s https://x.com/user/status/123456
  %(prog)s https://x.com/user/status/123456 --output ~/Downloads
  %(prog)s https://twitter.com/user/status/123456 -o /tmp
        """
    )
    parser.add_argument(
        "url",
        help="X/Twitter 推文链接"
    )
    parser.add_argument(
        "-o", "--output",
        help="输出目录（默认: ~/Downloads）",
        default=None
    )

    args = parser.parse_args()

    # 运行下载
    success = asyncio.run(download_video(args.url, args.output))
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
