from __future__ import annotations

import logging
from telegram import Update
from telegram.ext import ContextTypes
from config import Config
from handlers.link_handler import LinkHandler
from handlers.youtube_handler import YouTubeHandler
from utils.validators import detect_platform
from utils.formatter import format_media_message


class MessageHandler:
    """Telegram 消息处理器"""

    logger = logging.getLogger(__name__)

    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self.link_handler = LinkHandler(self.config)
        self.ytb_handler = YouTubeHandler(self.config)

    def _check_whitelist(self, update: Update) -> bool:
        """检查用户是否在白名单中"""
        if not update.effective_user:
            return False
        user_id = update.effective_user.id
        if not self.config.is_user_allowed(user_id):
            self.logger.warning(f"Unauthorized access attempt from user_id: {user_id}")
            return False
        return True

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """处理 /start 命令"""
        if not self._check_whitelist(update):
            await update.message.reply_text("❌ 你没有权限使用此 Bot")
            return

        welcome_message = """👋 欢迎使用 XVideo！请发送一条 X、Twitter 或 YouTube 链接。

示例
• https://x.com/user/status/123456
• https://youtu.be/dQw4w9WgXcQ

发送 /help 查看返回内容。"""
        await update.message.reply_text(welcome_message)

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """处理 /help 命令"""
        if not self._check_whitelist(update):
            await update.message.reply_text("❌ 你没有权限使用此 Bot")
            return

        help_message = """每次请单独发送一个链接。

• X / Twitter 支持推文正文、视频、动图和图片链接。
• YouTube 返回标题、简介摘要和视频页面链接。选择画质或提取音频请使用网页。
• 内容不可用时，请确认链接正确且服务能够访问。"""
        await update.message.reply_text(help_message)

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """处理普通消息"""
        if not update.message:
            return

        if not self._check_whitelist(update):
            await update.message.reply_text("❌ 你没有权限使用此 Bot")
            return

        # 获取消息文本
        text = (update.message.text or "").strip()

        if not text:
            return

        # 检查是否为受支持平台链接（X / YouTube）
        platform = detect_platform(text)
        if not platform:
            await update.message.reply_text("❌ 请发送有效的 X/Twitter 推文或 YouTube 视频链接")
            return

        # 发送处理中消息
        processing_msg = await update.message.reply_text("⏳ 正在解析...")

        try:
            if platform == "youtube":
                content = await self.ytb_handler.extract_youtube_info(text)
            else:
                # 统一使用双引擎全量解析（支持多视频、实况动图、多原图及原格式正文）
                content = await self.link_handler.extract_full_tweet(text)
        except Exception as e:
            await update.message.reply_text("❌ 处理失败，请稍后重试")
            self.logger.error(f"Failed to handle {text[:50]}...: {e}", exc_info=True)
            return
        finally:
            try:
                await processing_msg.delete()
            except Exception:
                pass

        await update.message.reply_text(format_media_message(content))
