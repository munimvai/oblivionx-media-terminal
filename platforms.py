"""Supported platforms. key -> (label, set of host names). Subdomains match automatically."""

PLATFORMS = {
    # Featured (shown as chips next to the link field)
    "youtube": ("YouTube", {"youtube.com", "youtu.be", "youtube-nocookie.com"}),
    "instagram": ("Instagram", {"instagram.com", "instagr.am"}),
    "tiktok": ("TikTok", {"tiktok.com"}),
    "facebook": ("Facebook", {"facebook.com", "fb.watch", "fb.com", "fb.me"}),
    "twitter": ("X / Twitter", {"twitter.com", "x.com"}),
    "reddit": ("Reddit", {"reddit.com", "redd.it"}),
    # More social networks
    "threads": ("Threads", {"threads.net", "threads.com"}),
    "snapchat": ("Snapchat", {"snapchat.com"}),
    "pinterest": ("Pinterest", {"pinterest.com", "pin.it"}),
    "bluesky": ("Bluesky", {"bsky.app"}),
    "linkedin": ("LinkedIn", {"linkedin.com"}),
    "tumblr": ("Tumblr", {"tumblr.com"}),
    "weibo": ("Weibo", {"weibo.com", "weibo.cn"}),
    "douyin": ("Douyin", {"douyin.com"}),
    "likee": ("Likee", {"likee.video"}),
    "vk": ("VK", {"vk.com", "vk.ru", "vkvideo.ru"}),
    "okru": ("OK.ru", {"ok.ru"}),
    "9gag": ("9GAG", {"9gag.com"}),
    "imgur": ("Imgur", {"imgur.com"}),
    # Video and streaming platforms
    "vimeo": ("Vimeo", {"vimeo.com"}),
    "twitch": ("Twitch", {"twitch.tv"}),
    "kick": ("Kick", {"kick.com"}),
    "dailymotion": ("Dailymotion", {"dailymotion.com", "dai.ly"}),
    "bilibili": ("Bilibili", {"bilibili.com", "b23.tv"}),
    "rumble": ("Rumble", {"rumble.com"}),
    "odysee": ("Odysee", {"odysee.com"}),
    "bitchute": ("BitChute", {"bitchute.com"}),
    "streamable": ("Streamable", {"streamable.com"}),
    "loom": ("Loom", {"loom.com"}),
    "medal": ("Medal", {"medal.tv"}),
    "soundcloud": ("SoundCloud", {"soundcloud.com"}),
}

FEATURED = ["youtube", "instagram", "tiktok", "facebook", "twitter", "reddit"]
