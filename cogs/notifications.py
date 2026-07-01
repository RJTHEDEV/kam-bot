import discord
from discord.ext import commands, tasks
import aiohttp
import xml.etree.ElementTree as ET
import json
import re
import os
import random
from utils.embeds import KamEmbeds

class Notifications(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.check_youtube.start()
        self.check_twitch.start()
        self.check_kick.start()
        self.check_tiktok.start()

    def cog_unload(self):
        self.check_youtube.cancel()
        self.check_twitch.cancel()
        self.check_kick.cancel()
        self.check_tiktok.cancel()

    @commands.hybrid_group(name="alerts", description="Setup automated notifications for content creators.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def notify_group(self, ctx):
        await ctx.send("Use `/alerts list`, `/alerts twitch`, `/alerts kick`, `/alerts youtube`, `/alerts tiktok`, or `/alerts link_user`.", ephemeral=True)

    async def _handle_live_role(self, guild_id, discord_user_id, add=True):
        if not discord_user_id: 
            return
        try:
            guild = self.bot.get_guild(guild_id)
            if not guild: 
                return
            member = guild.get_member(discord_user_id)
            if not member:
                try:
                    member = await guild.fetch_member(discord_user_id)
                except:
                    return
            if not member: 
                return
            
            async with self.bot.db.execute("SELECT role_id FROM live_roles WHERE guild_id = ?", (guild_id,)) as cursor:
                row = await cursor.fetchone()
                if not row: 
                    return
                live_role = guild.get_role(row[0])
                if not live_role: 
                    return
                
            if add:
                if live_role not in member.roles:
                    await member.add_roles(live_role, reason="Streamer Alert Live Role")
            else:
                if live_role in member.roles:
                    await member.remove_roles(live_role, reason="Streamer Alert Live Role")
        except Exception as e:
            print(f"Failed to handle live role for {discord_user_id}: {e}")

    @notify_group.command(name="list", description="List all active content alerts in this server.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def list_alerts(self, ctx):
        embed = discord.Embed(title="📡 Active Streamer Alerts", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None)
        
        async def fetch_alerts(table_name, name_col):
            async with self.bot.db.execute(f"SELECT {name_col}, channel_id, discord_user_id FROM {table_name} WHERE guild_id = ?", (ctx.guild.id,)) as cursor:
                return await cursor.fetchall()

        # YouTube
        yt_alerts = await fetch_alerts('youtube_alerts', 'youtube_channel_id')
        if yt_alerts:
            lines = []
            for channel_id, discord_channel, discord_user_id in yt_alerts:
                user_ping = f" (Linked: <@{discord_user_id}>)" if discord_user_id else ""
                lines.append(f"• YouTube: `{channel_id}` -> <#{discord_channel}>{user_ping}")
            embed.add_field(name="YouTube Channels", value="\n".join(lines), inline=False)
            
        # Twitch
        tw_alerts = await fetch_alerts('twitch_alerts', 'twitch_username')
        if tw_alerts:
            lines = []
            for username, discord_channel, discord_user_id in tw_alerts:
                user_ping = f" (Linked: <@{discord_user_id}>)" if discord_user_id else ""
                lines.append(f"• Twitch: `@{username}` -> <#{discord_channel}>{user_ping}")
            embed.add_field(name="Twitch Streamers", value="\n".join(lines), inline=False)
            
        # Kick
        kick_alerts = await fetch_alerts('kick_alerts', 'kick_username')
        if kick_alerts:
            lines = []
            for username, discord_channel, discord_user_id in kick_alerts:
                user_ping = f" (Linked: <@{discord_user_id}>)" if discord_user_id else ""
                lines.append(f"• Kick: `@{username}` -> <#{discord_channel}>{user_ping}")
            embed.add_field(name="Kick Streamers", value="\n".join(lines), inline=False)
            
        # TikTok
        tk_alerts = await fetch_alerts('tiktok_alerts', 'tiktok_username')
        if tk_alerts:
            lines = []
            for username, discord_channel, discord_user_id in tk_alerts:
                user_ping = f" (Linked: <@{discord_user_id}>)" if discord_user_id else ""
                lines.append(f"• TikTok: `@{username}` -> <#{discord_channel}>{user_ping}")
            embed.add_field(name="TikTok Creators", value="\n".join(lines), inline=False)
            
        if not len(embed.fields):
            embed.description = "No streamer notifications are configured in this server. Use `/alerts <platform>` to get started!"
            
        await ctx.send(embed=embed)

    @notify_group.command(name="youtube", description="Add a YouTube channel for stream and upload alerts.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def add_youtube(self, ctx, channel_id: str, discord_channel: discord.TextChannel, discord_user: discord.Member = None, custom_message: str = "@everyone"):
        if not channel_id.startswith("UC"):
            await ctx.send(embed=KamEmbeds.error("Invalid Channel ID", "YouTube Channel IDs must begin with **UC**."), ephemeral=True)
            return

        async with self.bot.db.execute("SELECT id FROM youtube_alerts WHERE guild_id = ? AND youtube_channel_id = ?", (ctx.guild.id, channel_id)) as cursor:
            if await cursor.fetchone():
                await ctx.send(embed=KamEmbeds.error("Duplicate Alert", "This YouTube channel is already monitored in this server."), ephemeral=True)
                return

        # Fetch latest video as baseline
        last_video_id = ""
        try:
            async with aiohttp.ClientSession() as session:
                url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
                async with session.get(url) as resp:
                    if resp.status == 200:
                        text = await resp.text()
                        root = ET.fromstring(text)
                        ns = {'atom': 'http://www.w3.org/2005/Atom'}
                        entry = root.find('atom:entry', ns)
                        if entry is not None:
                            last_video_id = entry.find('atom:id', ns).text.replace('yt:video:', '')
        except Exception as e:
            print(f"Error fetching initial YouTube feed: {e}")

        await self.bot.db.execute(
            "INSERT INTO youtube_alerts (guild_id, channel_id, youtube_channel_id, last_video_id, discord_user_id, custom_message) VALUES (?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, discord_channel.id, channel_id, last_video_id, discord_user.id if discord_user else None, custom_message)
        )
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "YouTube Alert Configured", 
            f"Successfully set up notifications for Channel `{channel_id}`!\nAlert posts will be sent to {discord_channel.mention}."
        ))

    @notify_group.command(name="remove_youtube", description="Stop monitoring a YouTube channel.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def remove_youtube(self, ctx, channel_id: str):
        await self.bot.db.execute("DELETE FROM youtube_alerts WHERE guild_id = ? AND youtube_channel_id = ?", (ctx.guild.id, channel_id))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("YouTube Alert Removed", f"Successfully stopped tracking YouTube Channel `{channel_id}`."))

    @notify_group.command(name="twitch", description="Add a Twitch streamer to post notifications for.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def add_twitch(self, ctx, twitch_username: str, discord_channel: discord.TextChannel, discord_user: discord.Member = None, custom_message: str = "@everyone"):
        username_clean = twitch_username.lower().strip()
        async with self.bot.db.execute("SELECT id FROM twitch_alerts WHERE guild_id = ? AND twitch_username = ?", (ctx.guild.id, username_clean)) as cursor:
            if await cursor.fetchone():
                await ctx.send(embed=KamEmbeds.error("Duplicate Alert", "This Twitch streamer is already monitored in this server."), ephemeral=True)
                return

        await self.bot.db.execute(
            "INSERT INTO twitch_alerts (guild_id, channel_id, twitch_username, is_live, discord_user_id, custom_message) VALUES (?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, discord_channel.id, username_clean, 0, discord_user.id if discord_user else None, custom_message)
        )
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Twitch Alert Configured", 
            f"Successfully set up live notifications for `@{username_clean}`!\nAlert posts will be sent to {discord_channel.mention}."
        ))

    @notify_group.command(name="remove_twitch", description="Stop monitoring a Twitch streamer.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def remove_twitch(self, ctx, twitch_username: str):
        username_clean = twitch_username.lower().strip()
        await self.bot.db.execute("DELETE FROM twitch_alerts WHERE guild_id = ? AND twitch_username = ?", (ctx.guild.id, username_clean))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Twitch Alert Removed", f"Successfully stopped tracking Twitch streamer `@{username_clean}`."))

    @notify_group.command(name="kick", description="Add a Kick streamer to post notifications for.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def add_kick(self, ctx, kick_username: str, discord_channel: discord.TextChannel, discord_user: discord.Member = None, custom_message: str = "@everyone"):
        username_clean = kick_username.lower().strip()
        async with self.bot.db.execute("SELECT id FROM kick_alerts WHERE guild_id = ? AND kick_username = ?", (ctx.guild.id, username_clean)) as cursor:
            if await cursor.fetchone():
                await ctx.send(embed=KamEmbeds.error("Duplicate Alert", "This Kick streamer is already monitored in this server."), ephemeral=True)
                return

        await self.bot.db.execute(
            "INSERT INTO kick_alerts (guild_id, channel_id, kick_username, is_live, discord_user_id, custom_message) VALUES (?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, discord_channel.id, username_clean, 0, discord_user.id if discord_user else None, custom_message)
        )
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Kick Alert Configured", 
            f"Successfully set up live notifications for `@{username_clean}`!\nAlert posts will be sent to {discord_channel.mention}."
        ))

    @notify_group.command(name="remove_kick", description="Stop monitoring a Kick streamer.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def remove_kick(self, ctx, kick_username: str):
        username_clean = kick_username.lower().strip()
        await self.bot.db.execute("DELETE FROM kick_alerts WHERE guild_id = ? AND kick_username = ?", (ctx.guild.id, username_clean))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Kick Alert Removed", f"Successfully stopped tracking Kick streamer `@{username_clean}`."))

    @notify_group.command(name="tiktok", description="Add a TikTok creator to post notifications for.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def add_tiktok(self, ctx, tiktok_username: str, discord_channel: discord.TextChannel, discord_user: discord.Member = None, custom_message: str = "@everyone"):
        username_clean = tiktok_username.lower().replace("@", "").strip()
        
        last_video_id = ""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f'https://www.tikwm.com/api/user/posts?unique_id={username_clean}&count=1') as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if data.get('data') and data['data'].get('videos'):
                            last_video_id = data['data']['videos'][0]['video_id']
        except Exception as e:
            print(f"Failed to fetch initial TikTok video: {e}")

        async with self.bot.db.execute("SELECT id FROM tiktok_alerts WHERE guild_id = ? AND tiktok_username = ?", (ctx.guild.id, username_clean)) as cursor:
            if await cursor.fetchone():
                await ctx.send(embed=KamEmbeds.error("Duplicate Alert", "This TikTok creator is already monitored in this server."), ephemeral=True)
                return

        await self.bot.db.execute(
            "INSERT INTO tiktok_alerts (guild_id, channel_id, tiktok_username, is_live, last_video_id, discord_user_id, custom_message) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, discord_channel.id, username_clean, 0, last_video_id, discord_user.id if discord_user else None, custom_message)
        )
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "TikTok Alert Configured", 
            f"Successfully set up live and upload alerts for `@{username_clean}`!\nAlert posts will be sent to {discord_channel.mention}."
        ))

    @notify_group.command(name="remove_tiktok", description="Stop monitoring a TikTok creator.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def remove_tiktok(self, ctx, tiktok_username: str):
        username_clean = tiktok_username.lower().replace("@", "").strip()
        await self.bot.db.execute("DELETE FROM tiktok_alerts WHERE guild_id = ? AND tiktok_username = ?", (ctx.guild.id, username_clean))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("TikTok Alert Removed", f"Successfully stopped tracking TikTok creator `@{username_clean}`."))

    @notify_group.command(name="link_user", description="Link a Discord user to an existing alert (pings user and grants Live role).")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def link_user(self, ctx, platform: str, streamer_username: str, discord_user: discord.Member):
        platform = platform.lower().strip()
        if platform not in ["twitch", "youtube", "kick", "tiktok"]:
            await ctx.send(embed=KamEmbeds.error("Invalid Platform", "Platform must be one of: twitch, youtube, kick, tiktok."), ephemeral=True)
            return
            
        table_map = {
            "twitch": "twitch_alerts",
            "youtube": "youtube_alerts",
            "kick": "kick_alerts",
            "tiktok": "tiktok_alerts"
        }
        
        table = table_map[platform]
        column = "twitch_username" if platform == "twitch" else "youtube_channel_id" if platform == "youtube" else "kick_username" if platform == "kick" else "tiktok_username"
        
        streamer_id = streamer_username.lower().replace("@", "").strip() if platform != "youtube" else streamer_username.strip()
            
        async with self.bot.db.execute(f"SELECT id FROM {table} WHERE guild_id = ? AND {column} = ?", (ctx.guild.id, streamer_id)) as cursor:
            if not await cursor.fetchone():
                await ctx.send(embed=KamEmbeds.error("Not Found", f"No existing alert found for {platform.capitalize()} streamer `{streamer_id}`."), ephemeral=True)
                return
                
        await self.bot.db.execute(
            f"UPDATE {table} SET discord_user_id = ? WHERE guild_id = ? AND {column} = ?",
            (discord_user.id, ctx.guild.id, streamer_id)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success(
            "User Linked Successfully",
            f"Successfully linked {discord_user.mention} to the **{platform.capitalize()}** alert for `{streamer_id}`!\nThey will get the Live role and personal ping when live."
        ))

    @commands.hybrid_command(name="set_live_role", description="Admin: Configure the role awarded to active live streamers.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def set_live_role(self, ctx, role: discord.Role):
        await self.bot.db.execute("INSERT OR REPLACE INTO live_roles (guild_id, role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Live Role Saved", f"Auto-Live role has been set to {role.mention}."))

    @tasks.loop(minutes=5.0)
    async def check_youtube(self):
        await self.bot.wait_until_ready()
        try:
            async with self.bot.db.execute("SELECT id, guild_id, channel_id, youtube_channel_id, last_video_id, discord_user_id, custom_message FROM youtube_alerts") as cursor:
                alerts = await cursor.fetchall()
            if not alerts: 
                return
            
            async with aiohttp.ClientSession() as session:
                for alert in alerts:
                    db_id, guild_id, discord_channel_id, yt_channel_id, db_last_video_id, discord_user_id, custom_message = alert
                    
                    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={yt_channel_id}"
                    async with session.get(url) as resp:
                        if resp.status != 200: 
                            continue
                        text = await resp.text()
                        
                    root = ET.fromstring(text)
                    ns = {
                        'atom': 'http://www.w3.org/2005/Atom',
                        'media': 'http://search.yahoo.com/mrss/'
                    }
                    
                    author = root.find('atom:author/atom:name', ns)
                    author_name = author.text if author is not None else "YouTube Creator"
                    
                    entry = root.find('atom:entry', ns)
                    if entry is None: 
                        continue
                        
                    video_id = entry.find('atom:id', ns).text.replace('yt:video:', '')
                    
                    if video_id != db_last_video_id:
                        title = entry.find('atom:title', ns).text
                        link = entry.find('atom:link', ns).attrib['href']
                        
                        media_group = entry.find('media:group', ns)
                        thumbnail_url = ""
                        description = ""
                        
                        if media_group is not None:
                            thumbnail = media_group.find('media:thumbnail', ns)
                            if thumbnail is not None:
                                thumbnail_url = thumbnail.attrib['url']
                            
                            desc_elem = media_group.find('media:description', ns)
                            if desc_elem is not None and desc_elem.text:
                                description = desc_elem.text[:200] + "..." if len(desc_elem.text) > 200 else desc_elem.text

                        avatar_url = "https://upload.wikimedia.org/wikipedia/commons/e/ef/Youtube_logo_2015.jpg"
                        api_key = os.getenv("YOUTUBE_API_KEY")
                        if api_key:
                            try:
                                api_url = f"https://www.googleapis.com/youtube/v3/channels?part=snippet&id={yt_channel_id}&key={api_key}"
                                async with session.get(api_url) as api_resp:
                                    if api_resp.status == 200:
                                        api_data = await api_resp.json()
                                        if api_data.get('items'):
                                            avatar_url = api_data['items'][0]['snippet']['thumbnails']['high']['url']
                            except Exception as e:
                                print(f"Failed to fetch YouTube avatar: {e}")

                        await self.bot.db.execute("UPDATE youtube_alerts SET last_video_id = ? WHERE id = ?", (video_id, db_id))
                        await self.bot.db.commit()
                        
                        channel = self.bot.get_channel(discord_channel_id)
                        if channel:
                            embed = discord.Embed(
                                title=title, 
                                description=description,
                                url=link, 
                                color=0xFF0000,
                                timestamp=discord.utils.utcnow()
                            )
                            embed.set_author(name=author_name, icon_url=avatar_url, url=f"https://www.youtube.com/channel/{yt_channel_id}")
                            
                            if thumbnail_url:
                                embed.set_image(url=thumbnail_url)
                                
                            embed.set_footer(text="YouTube", icon_url="https://upload.wikimedia.org/wikipedia/commons/e/ef/Youtube_logo_2015.jpg")
                                
                            view = discord.ui.View()
                            view.add_item(discord.ui.Button(label="Watch Video", style=discord.ButtonStyle.link, url=link))
                            view.add_item(discord.ui.Button(label="Channel", style=discord.ButtonStyle.link, url=f"https://www.youtube.com/channel/{yt_channel_id}"))
                            
                            if discord_user_id:
                                content = f"{custom_message}\n🎉 <@{discord_user_id}> just posted a new video!"
                            else:
                                content = f"{custom_message}\n🎉 **{author_name}** just posted a new video!"
                            await channel.send(content=content, embed=embed, view=view)
                            
        except Exception as e:
            print(f"Error in youtube alert loop: {e}")

    @tasks.loop(minutes=3.0)
    async def check_twitch(self):
        client_id = os.getenv("TWITCH_CLIENT_ID")
        client_secret = os.getenv("TWITCH_CLIENT_SECRET")
        if not client_id or not client_secret: 
            return
        
        await self.bot.wait_until_ready()
        try:
            async with self.bot.db.execute("SELECT id, guild_id, channel_id, twitch_username, is_live, discord_user_id, custom_message FROM twitch_alerts") as cursor:
                alerts = await cursor.fetchall()
            if not alerts: 
                return
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://id.twitch.tv/oauth2/token",
                    params={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "grant_type": "client_credentials"
                    }
                ) as resp:
                    if resp.status != 200: 
                        return
                    token_data = await resp.json()
                    access_token = token_data.get("access_token")
                    
                if not access_token: 
                    return
                
                headers = {
                    "Client-ID": client_id,
                    "Authorization": f"Bearer {access_token}"
                }
                
                for alert in alerts:
                    db_id, guild_id, discord_channel_id, twitch_username, db_is_live, discord_user_id, custom_message = alert
                    
                    async with session.get(f"https://api.twitch.tv/helix/streams?user_login={twitch_username}", headers=headers) as resp:
                        if resp.status != 200: 
                            continue
                        data = await resp.json()
                        
                    stream_data = data.get("data", [])
                    is_live_now = 1 if len(stream_data) > 0 else 0
                    
                    if is_live_now and not db_is_live:
                        await self._handle_live_role(guild_id, discord_user_id, add=True)
                        stream = stream_data[0]
                        title = stream.get("title", "No Title")
                        game = stream.get("game_name", "Just Chatting")
                        thumbnail_url = stream.get("thumbnail_url", "").replace("{width}", "1280").replace("{height}", "720")
                        viewer_count = stream.get("viewer_count", 0)
                        
                        await self.bot.db.execute("UPDATE twitch_alerts SET is_live = 1 WHERE id = ?", (db_id,))
                        await self.bot.db.commit()
                        
                        profile_image_url = "https://pngimg.com/uploads/twitch/twitch_PNG27.png"
                        async with session.get(f"https://api.twitch.tv/helix/users?login={twitch_username}", headers=headers) as u_resp:
                            if u_resp.status == 200:
                                u_data = await u_resp.json()
                                if u_data.get("data"):
                                    profile_image_url = u_data["data"][0].get("profile_image_url", profile_image_url)

                        channel = self.bot.get_channel(discord_channel_id)
                        if channel:
                            url = f"https://twitch.tv/{twitch_username}"
                            embed = discord.Embed(
                                title=title, 
                                url=url, 
                                color=0x9146FF,
                                timestamp=discord.utils.utcnow()
                            )
                            embed.set_author(name=f"{twitch_username} is LIVE on Twitch!", icon_url="https://pngimg.com/uploads/twitch/twitch_PNG27.png", url=url)
                            embed.set_thumbnail(url=profile_image_url)
                            embed.add_field(name="🎮 Playing", value=f"**{game}**", inline=True)
                            embed.add_field(name="👥 Viewers", value=f"**{viewer_count}**", inline=True)
                            
                            if thumbnail_url:
                                embed.set_image(url=f"{thumbnail_url}?r={random.randint(1,10000)}")
                                
                            embed.set_footer(text="Twitch", icon_url="https://pngimg.com/uploads/twitch/twitch_PNG27.png")
                                
                            view = discord.ui.View()
                            view.add_item(discord.ui.Button(label="Watch Stream", style=discord.ButtonStyle.link, url=url))
                            
                            if discord_user_id:
                                content = f"{custom_message}\n🔴 <@{discord_user_id}> is live now!"
                            else:
                                content = f"{custom_message}\n🔴 **{twitch_username}** is live now!"
                            await channel.send(content=content, embed=embed, view=view)
                            
                    elif not is_live_now and db_is_live:
                        await self.bot.db.execute("UPDATE twitch_alerts SET is_live = 0 WHERE id = ?", (db_id,))
                        await self.bot.db.commit()
                        await self._handle_live_role(guild_id, discord_user_id, add=False)
                        
        except Exception as e:
            print(f"Error in twitch alert loop: {e}")

    @tasks.loop(minutes=3.0)
    async def check_kick(self):
        await self.bot.wait_until_ready()
        try:
            async with self.bot.db.execute("SELECT id, guild_id, channel_id, kick_username, is_live, discord_user_id, custom_message FROM kick_alerts") as cursor:
                alerts = await cursor.fetchall()
            if not alerts: 
                return
            
            async with aiohttp.ClientSession() as session:
                for alert in alerts:
                    db_id, guild_id, discord_channel_id, kick_username, db_is_live, discord_user_id, custom_message = alert
                    
                    is_live_now = False
                    try:
                        async with session.get(f'https://kick.com/api/v1/channels/{kick_username}') as resp:
                            if resp.status == 200:
                                data = await resp.json()
                                if data.get('livestream'):
                                    is_live_now = True
                                    title = data['livestream']['session_title']
                                    thumbnail_url = data['livestream']['thumbnail']['url']
                                    game = data['livestream']['categories'][0]['name'] if data['livestream']['categories'] else "Kick Stream"
                                    viewer_count = data['livestream']['viewer_count']
                                    avatar_url = data['user']['profile_pic']
                    except Exception as e:
                        print(f"Kick check failed for {kick_username}: {e}")
                        continue
                        
                    if is_live_now and not db_is_live:
                        await self._handle_live_role(guild_id, discord_user_id, add=True)
                        await self.bot.db.execute("UPDATE kick_alerts SET is_live = 1 WHERE id = ?", (db_id,))
                        await self.bot.db.commit()
                        
                        channel = self.bot.get_channel(discord_channel_id)
                        if channel:
                            url = f"https://kick.com/{kick_username}"
                            embed = discord.Embed(
                                title=title, 
                                url=url, 
                                color=0x53FC18,
                                timestamp=discord.utils.utcnow()
                            )
                            embed.set_author(name=f"{kick_username} is LIVE on Kick!", icon_url="https://cdn.iconscout.com/icon/free/png-256/free-kick-logo-icon-download-in-svg-png-gif-file-formats--social-media-company-brand-pack-logos-icons-2674087.png", url=url)
                            if avatar_url: 
                                embed.set_thumbnail(url=avatar_url)
                            embed.add_field(name="🎮 Playing", value=f"**{game}**", inline=True)
                            embed.add_field(name="👥 Viewers", value=f"**{viewer_count}**", inline=True)
                            if thumbnail_url:
                                embed.set_image(url=f"{thumbnail_url}?r={random.randint(1,10000)}")
                                
                            embed.set_footer(text="Kick", icon_url="https://cdn.iconscout.com/icon/free/png-256/free-kick-logo-icon-download-in-svg-png-gif-file-formats--social-media-company-brand-pack-logos-icons-2674087.png")
                                
                            view = discord.ui.View()
                            view.add_item(discord.ui.Button(label="Watch Stream", style=discord.ButtonStyle.link, url=url))
                            
                            if discord_user_id:
                                content = f"{custom_message}\n🟢 <@{discord_user_id}> is live now!"
                            else:
                                content = f"{custom_message}\n🟢 **{kick_username}** is live now!"
                            await channel.send(content=content, embed=embed, view=view)
                            
                    elif not is_live_now and db_is_live:
                        await self.bot.db.execute("UPDATE kick_alerts SET is_live = 0 WHERE id = ?", (db_id,))
                        await self.bot.db.commit()
                        await self._handle_live_role(guild_id, discord_user_id, add=False)
        except Exception as e:
            print(f"Error in kick alert loop: {e}")

    @tasks.loop(minutes=3.0)
    async def check_tiktok(self):
        await self.bot.wait_until_ready()
        try:
            async with self.bot.db.execute("SELECT id, guild_id, channel_id, tiktok_username, is_live, last_video_id, discord_user_id, custom_message FROM tiktok_alerts") as cursor:
                alerts = await cursor.fetchall()
            if not alerts: 
                return
            
            async with aiohttp.ClientSession() as session:
                for alert in alerts:
                    db_id, guild_id, discord_channel_id, tiktok_username, db_is_live, db_last_video_id, discord_user_id, custom_message = alert
                    
                    is_live_now = False
                    try:
                        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
                        async with session.get(f'https://www.tiktok.com/@{tiktok_username}/live', headers=headers) as resp:
                            text = await resp.text()
                            if '"status":2' in text or '"roomStatus":2' in text:
                                is_live_now = True
                    except Exception as e:
                        print(f"TikTok Live check failed for {tiktok_username}: {e}")
                        
                    if is_live_now and not db_is_live:
                        await self._handle_live_role(guild_id, discord_user_id, add=True)
                        await self.bot.db.execute("UPDATE tiktok_alerts SET is_live = 1 WHERE id = ?", (db_id,))
                        await self.bot.db.commit()
                        
                        channel = self.bot.get_channel(discord_channel_id)
                        if channel:
                            url = f"https://www.tiktok.com/@{tiktok_username}/live"
                            
                            stream_title = f"@{tiktok_username} is Live on TikTok!"
                            cover_url = None
                            avatar_url = None
                            
                            match = re.search(r'<script id="SIGI_STATE".*?>(.*?)</script>', text)
                            if match:
                                try:
                                    data = json.loads(match.group(1))
                                    live_room = data.get("LiveRoom", {}).get("liveRoomUserInfo", {})
                                    user_data = live_room.get("user", {})
                                    room_data = live_room.get("liveRoom", {})
                                    
                                    if room_data.get("title"):
                                        stream_title = room_data.get("title")
                                    if room_data.get("coverUrl"):
                                        cover_url = room_data.get("coverUrl")
                                    if user_data.get("avatarThumb"):
                                        avatar_url = user_data.get("avatarThumb")
                                except Exception:
                                    pass
                            
                            embed = discord.Embed(
                                title=stream_title, 
                                url=url, 
                                color=0xFE2C55,
                                timestamp=discord.utils.utcnow()
                            )
                            embed.set_author(name=f"@{tiktok_username}", icon_url=avatar_url or None, url=url)
                            embed.add_field(name="Status", value="🔴 LIVE NOW", inline=True)
                            
                            if cover_url:
                                embed.set_image(url=cover_url)
                            embed.set_footer(text="TikTok", icon_url="https://cdn.iconscout.com/icon/free/png-256/free-tiktok-logo-icon-download-in-svg-png-gif-file-formats--social-media-company-brand-pack-logos-icons-2674087.png")
                                
                            view = discord.ui.View()
                            view.add_item(discord.ui.Button(label="Watch Stream", style=discord.ButtonStyle.link, url=url))
                            
                            if discord_user_id:
                                content = f"{custom_message}\n🔴 <@{discord_user_id}> (**@{tiktok_username}**) is live now!"
                            else:
                                content = f"{custom_message}\n🔴 **@{tiktok_username}** is live now!"
                            await channel.send(content=content, embed=embed, view=view)
                            
                    elif not is_live_now and db_is_live:
                        await self.bot.db.execute("UPDATE tiktok_alerts SET is_live = 0 WHERE id = ?", (db_id,))
                        await self.bot.db.commit()
                        await self._handle_live_role(guild_id, discord_user_id, add=False)

                    try:
                        async with session.get(f'https://www.tikwm.com/api/user/posts?unique_id={tiktok_username}&count=1') as resp:
                            if resp.status == 200:
                                data = await resp.json()
                                if data.get('data') and data['data'].get('videos'):
                                    video = data['data']['videos'][0]
                                    video_id = video['video_id']
                                    
                                    if video_id != db_last_video_id:
                                        title = video.get('title', f"New TikTok from @{tiktok_username}")
                                        play_count = video.get('play_count', 0)
                                        digg_count = video.get('digg_count', 0)
                                        comment_count = video.get('comment_count', 0)
                                        cover_url = video.get('cover', '')
                                        
                                        author_info = video.get('author', {})
                                        avatar_url = author_info.get('avatar', 'https://cdn.iconscout.com/icon/free/png-256/free-tiktok-logo-icon-download-in-svg-png-gif-file-formats--social-media-company-brand-pack-logos-icons-2674087.png')
                                        nickname = author_info.get('nickname', f"@{tiktok_username}")
                                        
                                        await self.bot.db.execute("UPDATE tiktok_alerts SET last_video_id = ? WHERE id = ?", (video_id, db_id))
                                        await self.bot.db.commit()
                                        
                                        channel = self.bot.get_channel(discord_channel_id)
                                        if channel:
                                            url = f"https://www.tiktok.com/@{tiktok_username}/video/{video_id}"
                                            embed = discord.Embed(
                                                title=title, 
                                                url=url, 
                                                color=0xFE2C55,
                                                timestamp=discord.utils.utcnow()
                                            )
                                            embed.set_author(name=f"{nickname} (@{tiktok_username})", icon_url=avatar_url, url=f"https://www.tiktok.com/@{tiktok_username}")
                                            
                                            if cover_url: 
                                                embed.set_image(url=cover_url)
                                                
                                            embed.add_field(name="👀 Views", value=f"{play_count:,}", inline=True)
                                            embed.add_field(name="❤️ Likes", value=f"{digg_count:,}", inline=True)
                                            embed.add_field(name="💬 Comments", value=f"{comment_count:,}", inline=True)
                                            
                                            embed.set_footer(text="TikTok", icon_url="https://cdn.iconscout.com/icon/free/png-256/free-tiktok-logo-icon-download-in-svg-png-gif-file-formats--social-media-company-brand-pack-logos-icons-2674087.png")
                                                
                                            view = discord.ui.View()
                                            view.add_item(discord.ui.Button(label="Watch Video", style=discord.ButtonStyle.link, url=url))
                                            
                                            if discord_user_id:
                                                content = f"{custom_message}\n🎵 <@{discord_user_id}> (**{nickname}**) just posted a new TikTok!"
                                            else:
                                                content = f"{custom_message}\n🎵 **{nickname}** (@{tiktok_username}) just posted a new TikTok!"
                                            await channel.send(content=content, embed=embed, view=view)
                    except Exception as e:
                        print(f"TikTok Video check failed for {tiktok_username}: {e}")

        except Exception as e:
            print(f"Error in tiktok alert loop: {e}")

    @check_youtube.before_loop
    async def before_check_youtube(self):
        await self.bot.wait_until_ready()

    @check_twitch.before_loop
    async def before_check_twitch(self):
        await self.bot.wait_until_ready()

    @check_kick.before_loop
    async def before_check_kick(self):
        await self.bot.wait_until_ready()

    @check_tiktok.before_loop
    async def before_check_tiktok(self):
        await self.bot.wait_until_ready()

async def setup(bot):
    await bot.add_cog(Notifications(bot))
