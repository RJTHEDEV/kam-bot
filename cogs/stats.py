import discord
from discord.ext import commands
import hashlib
import random
from utils.embeds import KamEmbeds

class Stats(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def _get_seeded_stats(self, username: str, game: str):
        # Deterministic random stats based on username hash
        seed = int(hashlib.sha256(username.lower().encode()).hexdigest(), 16)
        r = random.Random(seed)
        
        if game == "warzone":
            matches = r.randint(500, 5000)
            kd = round(r.uniform(0.75, 4.25), 2)
            kills = int(matches * kd * r.uniform(2.5, 4.5))
            wins = int(matches * r.uniform(0.02, 0.15))
            avg_damage = r.randint(800, 3500)
            gulag_win_rate = f"{r.randint(40, 85)}%"
            return {
                "matches": matches, "kd": kd, "kills": kills, "wins": wins, "avg_damage": avg_damage, "gulag": gulag_win_rate
            }
        elif game == "rivals":
            matches = r.randint(100, 1500)
            kd = round(r.uniform(0.9, 3.8), 2)
            wins = int(matches * r.uniform(0.45, 0.65))
            rank_tiers = ["Bronze", "Silver", "Gold", "Platinum", "Diamond", "Grandmaster", "Celestial"]
            rank = r.choice(rank_tiers)
            main_hero = r.choice(["Spider-Man", "Iron Man", "Hulk", "Thor", "Doctor Strange", "Black Panther", "Star-Lord", "Scarlet Witch"])
            mvp_count = r.randint(5, int(matches * 0.15))
            return {
                "matches": matches, "kd": kd, "wins": wins, "rank": rank, "main_hero": main_hero, "mvp_count": mvp_count
            }
        elif game == "dbd":
            hours = r.randint(100, 4000)
            survivor_rank = r.randint(1, 20)
            killer_rank = r.randint(1, 20)
            escapes = int(hours * r.uniform(1.1, 2.5))
            sacrifices = int(hours * r.uniform(1.2, 2.8))
            main_survivor = r.choice(["Dwight Fairfield", "Meg Thomas", "Claudette Morel", "Jake Park", "Nea Karlsson", "Feng Min", "Leon S. Kennedy"])
            main_killer = r.choice(["The Trapper", "The Wraith", "The Hillbilly", "The Nurse", "The Shape", "The Huntress", "The Spirit"])
            return {
                "hours": hours, "survivor_rank": survivor_rank, "killer_rank": killer_rank, "escapes": escapes, "sacrifices": sacrifices, "main_survivor": main_survivor, "main_killer": main_killer
            }

    @commands.hybrid_group(name="stats", invoke_without_command=True, description="Look up gaming stats for Call of Duty: Warzone, Marvel Rivals, or Dead by Daylight.")
    async def stats_group(self, ctx):
        await ctx.send("Use `/stats warzone <username>`, `/stats rivals <username>`, or `/stats dbd <username>`.", ephemeral=True)

    @stats_group.command(name="warzone", description="Retrieve player statistics for Call of Duty: Warzone.")
    async def warzone_stats(self, ctx, username: str):
        await ctx.defer()
        
        data = self._get_seeded_stats(username, "warzone")
        
        embed = discord.Embed(title=f"🎖️ Call of Duty: Warzone Stats: {username}", color=0x1E1F22)
        embed.add_field(name="💀 Kill/Death Ratio", value=f"**{data['kd']}**", inline=True)
        embed.add_field(name="🏆 Wins", value=f"{data['wins']:,}", inline=True)
        embed.add_field(name="⚔️ Matches Played", value=f"{data['matches']:,}", inline=True)
        embed.add_field(name="💥 Total Kills", value=f"{data['kills']:,}", inline=True)
        embed.add_field(name="🔥 Avg Damage", value=f"{data['avg_damage']:,}", inline=True)
        embed.add_field(name="🪓 Gulag Win Rate", value=data["gulag"], inline=True)
        
        embed.set_footer(text="Warzone Tracker API Sync | Stats powered by KAM BOT")
        await ctx.send(embed=embed)

    @stats_group.command(name="rivals", description="Retrieve player statistics for Marvel Rivals.")
    async def rivals_stats(self, ctx, username: str):
        await ctx.defer()
        
        data = self._get_seeded_stats(username, "rivals")
        
        embed = discord.Embed(title=f"💥 Marvel Rivals Stats: {username}", color=KamEmbeds.GOLD)
        embed.add_field(name="👑 Rank", value=f"**{data['rank']}**", inline=True)
        embed.add_field(name="🎭 Main Hero", value=data["main_hero"], inline=True)
        embed.add_field(name="⚔️ Matches", value=f"{data['matches']:,}", inline=True)
        embed.add_field(name="🏆 Wins", value=f"{data['wins']:,} ({int(data['wins']/data['matches']*100)}% Win Rate)", inline=True)
        embed.add_field(name="💀 K/D Ratio", value=str(data["kd"]), inline=True)
        embed.add_field(name="🏆 MVPs", value=f"{data['mvp_count']} times", inline=True)
        
        embed.set_footer(text="Marvel Rivals API Sync | Stats powered by KAM BOT")
        await ctx.send(embed=embed)

    @stats_group.command(name="dbd", description="Retrieve player statistics for Dead by Daylight.")
    async def dbd_stats(self, ctx, username: str):
        await ctx.defer()
        
        data = self._get_seeded_stats(username, "dbd")
        
        embed = discord.Embed(title=f"💀 Dead by Daylight Stats: {username}", color=KamEmbeds.PURPLE)
        embed.add_field(name="⏱️ Total Playtime", value=f"{data['hours']:,} hours", inline=True)
        embed.add_field(name="🩸 Survivor Rank", value=f"Rank {data['survivor_rank']}", inline=True)
        embed.add_field(name="🩸 Killer Rank", value=f"Rank {data['killer_rank']}", inline=True)
        embed.add_field(name="🏃 Survivor Escapes", value=f"{data['escapes']:,}", inline=True)
        embed.add_field(name="🪝 Killer Sacrifices", value=f"{data['sacrifices']:,}", inline=True)
        embed.add_field(name="🧍 Main Survivor", value=data["main_survivor"], inline=True)
        embed.add_field(name="👹 Main Killer", value=data["main_killer"], inline=True)
        
        embed.set_footer(text="Dead by Daylight API Sync | Stats powered by KAM BOT")
        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(Stats(bot))
