import discord
from discord.ext import commands
import yt_dlp
import asyncio
from utils.embeds import KamEmbeds

# Suppress noise about console usage from errors
yt_dlp.utils.bug_reports_message = lambda *args, **kwargs: ''

ytdl_format_options = {
    'format': 'bestaudio/best',
    'outtmpl': '%(extractor)s-%(id)s-%(title)s.%(ext)s',
    'restrictfilenames': True,
    'noplaylist': True,
    'nocheckcertificate': True,
    'ignoreerrors': False,
    'logtostderr': False,
    'quiet': True,
    'no_warnings': True,
    'default_search': 'auto',
    'source_address': '0.0.0.0'
}

ffmpeg_options = {
    'options': '-vn',
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5'
}

ytdl = yt_dlp.YoutubeDL(ytdl_format_options)

class YTDLSource(discord.PCMVolumeTransformer):
    def __init__(self, source, *, data, volume=0.5):
        super().__init__(source, volume)
        self.data = data
        self.title = data.get('title')
        self.url = data.get('url')

    @classmethod
    async def from_url(cls, url, *, loop=None, stream=False):
        loop = loop or asyncio.get_event_loop()
        data = await loop.run_in_executor(None, lambda: ytdl.extract_info(url, download=not stream))

        if 'entries' in data:
            data = data['entries'][0]

        filename = data['url'] if stream else ytdl.prepare_filename(data)
        return cls(discord.FFmpegPCMAudio(filename, **ffmpeg_options), data=data)

class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="music", invoke_without_command=True, description="Music controls for voice channels.")
    async def music_group(self, ctx):
        await ctx.send("Use `/music play`, `/music search`, `/music pause`, `/music resume`, `/music stop`, or `/music join`", ephemeral=True)

    @music_group.command(description="Join your current voice channel.")
    async def join(self, ctx):
        if not ctx.author.voice:
            await ctx.send(embed=KamEmbeds.error("Voice Error", "You are not connected to a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        
        if ctx.voice_client is not None:
            await ctx.voice_client.move_to(channel)
            await ctx.send(embed=KamEmbeds.info("Voice Moved", f"Moved to **{channel.name}**"))
            return
        
        try:
            await channel.connect()
            await ctx.send(embed=KamEmbeds.success("Voice Connected", f"Joined **{channel.name}**"))
        except Exception as e:
            await ctx.send(embed=KamEmbeds.error("Voice Connection Failed", f"Failed to join voice channel!\nError: `{type(e).__name__}: {e}`"), ephemeral=True)

    @music_group.command(description="Play audio from a YouTube URL or search query.")
    async def play(self, ctx, *, query: str):
        if not ctx.voice_client:
            await ctx.invoke(self.join)
            if not ctx.voice_client:
                return
            
        async with ctx.typing():
            try:
                player = await YTDLSource.from_url(query, loop=self.bot.loop, stream=True)
                
                if ctx.voice_client.is_playing() or ctx.voice_client.is_paused():
                    ctx.voice_client.stop()
                    
                ctx.voice_client.play(player, after=lambda e: print(f'Player error: {e}') if e else None)
                await ctx.send(embed=KamEmbeds.success("Now Playing", f"🎵 **[{player.title}]({player.url})**"))
            except Exception as e:
                await ctx.send(embed=KamEmbeds.error("Playback Error", f"An error occurred while attempting to play: {e}"), ephemeral=True)

    @music_group.command(description="Stop the music and leave the voice channel.")
    async def stop(self, ctx):
        if ctx.voice_client:
            await ctx.voice_client.disconnect()
            await ctx.send(embed=KamEmbeds.success("Music Stopped", "Stopped playback and disconnected from voice channel."))
        else:
            await ctx.send(embed=KamEmbeds.error("Voice Error", "I am not connected to a voice channel."), ephemeral=True)

    @music_group.command(description="Pause the currently playing audio.")
    async def pause(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send(embed=KamEmbeds.success("Playback Paused", "⏸️ Music playback has been paused."))
        else:
            await ctx.send(embed=KamEmbeds.error("Pause Error", "Nothing is currently playing."), ephemeral=True)
            
    @music_group.command(description="Resume the currently paused audio.")
    async def resume(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send(embed=KamEmbeds.success("Playback Resumed", "▶️ Music playback has been resumed."))
        else:
            await ctx.send(embed=KamEmbeds.error("Resume Error", "Music is not currently paused."), ephemeral=True)

    @music_group.command(description="Search YouTube and select a song from the list.")
    async def search(self, ctx, *, query: str):
        msg = await ctx.send(embed=KamEmbeds.info("Searching", f"🔍 Searching YouTube for `{query}`..."))
        
        search_query = f"ytsearch5:{query}"
        
        try:
            data = await self.bot.loop.run_in_executor(None, lambda: ytdl.extract_info(search_query, download=False))
        except Exception as e:
            await msg.edit(embed=KamEmbeds.error("Search Error", f"Failed searching for `{query}`:\n{e}"))
            return
            
        if 'entries' not in data or not data['entries']:
            await msg.edit(embed=KamEmbeds.error("No Results", f"No search results found for `{query}`."))
            return
            
        entries = [e for e in data['entries'] if e]
        
        embed = discord.Embed(title=f"🔍 Search Results for: {query}", color=KamEmbeds.PURPLE)
        desc = ""
        for i, entry in enumerate(entries):
            title = entry.get('title', 'Unknown')
            uploader = entry.get('uploader', 'Unknown')
            duration = entry.get('duration', 0)
            duration_str = f"{duration // 60}:{duration % 60:02d}" if duration else "Unknown"
            desc += f"**{i+1}.** [{title}]({entry.get('webpage_url')}) - `{duration_str}` (by {uploader})\n"
            
        embed.description = desc
        embed.set_footer(text="Select a song from the dropdown menu below to play.")
        
        class SearchSelect(discord.ui.Select):
            def __init__(self, entries, bot):
                self.entries = entries
                self.bot = bot
                options = []
                for i, entry in enumerate(entries):
                    title = entry.get('title', 'Unknown')[:90]
                    options.append(discord.SelectOption(label=f"{i+1}. {title}", value=str(i)))
                super().__init__(placeholder="Select a song to play...", min_values=1, max_values=1, options=options)
                
            async def callback(self, interaction: discord.Interaction):
                await interaction.response.defer()
                index = int(self.values[0])
                entry = self.entries[index]
                url = entry.get('webpage_url') or entry.get('url')
                
                if not interaction.user.voice:
                    await interaction.followup.send(embed=KamEmbeds.error("Voice Error", "You must be in a voice channel to play music."), ephemeral=True)
                    return
                
                voice_client = interaction.guild.voice_client
                if not voice_client:
                    try:
                        await interaction.user.voice.channel.connect()
                        voice_client = interaction.guild.voice_client
                    except Exception as e:
                        await interaction.followup.send(embed=KamEmbeds.error("Voice Error", f"Failed to join voice channel: {e}"), ephemeral=True)
                        return
                elif voice_client.channel != interaction.user.voice.channel:
                    await voice_client.move_to(interaction.user.voice.channel)
                
                await interaction.message.edit(embed=KamEmbeds.info("Preparing Playback", f"🎵 Preparing to play **{entry.get('title')}**..."), view=None)
                
                try:
                    player = await YTDLSource.from_url(url, loop=self.bot.loop, stream=True)
                    if voice_client.is_playing() or voice_client.is_paused():
                        voice_client.stop()
                    
                    voice_client.play(player, after=lambda e: print(f'Player error: {e}') if e else None)
                    await interaction.followup.send(embed=KamEmbeds.success("Now Playing", f"🎵 **[{player.title}]({player.url})**"))
                except Exception as e:
                    await interaction.followup.send(embed=KamEmbeds.error("Playback Error", f"An error occurred while trying to play: {e}"), ephemeral=True)

        view = discord.ui.View(timeout=60)
        view.add_item(SearchSelect(entries, self.bot))
        
        await msg.edit(embed=embed, view=view)

async def setup(bot):
    await bot.add_cog(Music(bot))
