import discord
from discord.ext import commands, tasks
import random
import datetime
import math
from utils.embeds import KamEmbeds

class LeaderboardSelect(discord.ui.Select):
    def __init__(self, parent_view):
        self.parent_view = parent_view
        options = [
            discord.SelectOption(label="Richest (Topics)", emoji="💰", value="richest", description="Highest combined wallet and bank balance"),
            discord.SelectOption(label="Highest Level", emoji="📈", value="level", description="Highest chat XP and Level"),
            discord.SelectOption(label="Daily Streaks", emoji="🔥", value="work_shifts", description="Most daily reward check-ins in a row"),
        ]
        super().__init__(placeholder="Select a Leaderboard...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        self.parent_view.category = self.values[0]
        self.parent_view.page = 1
        await self.parent_view.update_leaderboard(interaction)

class LeaderboardView(discord.ui.View):
    def __init__(self, cog, guild, user):
        super().__init__(timeout=120)
        self.cog = cog
        self.guild = guild
        self.user = user
        self.page = 1
        self.category = "richest"
        self.add_item(LeaderboardSelect(self))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user == self.user

    async def get_data(self):
        per_page = 10
        offset = (self.page - 1) * per_page
        
        query_map = {
            "richest": ("SELECT user_id, pledges + bank AS val FROM users WHERE guild_id = ? ORDER BY val DESC LIMIT ? OFFSET ?", "Net Worth", "{val} Topics"),
            "level": ("SELECT user_id, xp AS val, level FROM users WHERE guild_id = ? ORDER BY val DESC LIMIT ? OFFSET ?", "Experience", "Level {level} (XP: {val})"),
            "work_shifts": ("SELECT user_id, daily_streak AS val FROM users WHERE guild_id = ? ORDER BY val DESC LIMIT ? OFFSET ?", "Daily Streak", "{val} days"),
        }
        
        query, stat_name, format_str = query_map[self.category]
        
        async with self.cog.bot.db.execute("SELECT COUNT(*) FROM users WHERE guild_id = ?", (self.guild.id,)) as cursor:
            total_users = (await cursor.fetchone())[0]
        
        total_pages = max(1, math.ceil(total_users / per_page))
        self.btn_prev.disabled = (self.page <= 1)
        self.btn_next.disabled = (self.page >= total_pages)
        
        async with self.cog.bot.db.execute(query, (self.guild.id, per_page, offset)) as cursor:
            rows = await cursor.fetchall()
            
        return rows, total_pages, stat_name, format_str, offset

    async def update_leaderboard(self, interaction: discord.Interaction):
        rows, total_pages, stat_name, format_str, offset = await self.get_data()
        
        titles = {
            "richest": "💰 Richest Topics Leaders",
            "level": "📈 Chat Level Leaders",
            "work_shifts": "🔥 Daily Streak Leaders",
        }
        
        embed = discord.Embed(title=titles[self.category], color=KamEmbeds.PURPLE)
        
        if not rows:
            embed.description = "No data available."
        else:
            for i, row in enumerate(rows, 1):
                rank = offset + i
                user_id = row[0]
                val = row[1]
                
                member = self.guild.get_member(user_id)
                name = member.display_name if member else f"User ID {user_id}"
                
                prefix = ""
                if rank == 1: prefix = "🥇 "
                elif rank == 2: prefix = "🥈 "
                elif rank == 3: prefix = "🥉 "
                else: prefix = f"#{rank} "
                
                if self.category == "level":
                    val_str = format_str.format(val=val, level=row[2])
                else:
                    val_str = format_str.format(val=val)
                    
                embed.add_field(name=f"{prefix}{name}", value=f"**{stat_name}:** {val_str}", inline=False)
                
        embed.set_footer(text=f"Page {self.page}/{total_pages} | Requested by {self.user.display_name}")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="◀ Previous", style=discord.ButtonStyle.secondary, row=1)
    async def btn_prev(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page -= 1
        await self.update_leaderboard(interaction)

    @discord.ui.button(label="Next ▶", style=discord.ButtonStyle.secondary, row=1)
    async def btn_next(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page += 1
        await self.update_leaderboard(interaction)


class BegView(discord.ui.View):
    def __init__(self, cog, user):
        super().__init__(timeout=60)
        self.cog = cog
        self.user = user

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.user:
            await interaction.response.send_message("You can't beg for someone else!", ephemeral=True)
            return False
        return True

    async def process_beg(self, interaction, target_name, success_chance, min_reward, max_reward, success_msgs, fail_msgs):
        for item in self.children:
            item.disabled = True
            
        embed = discord.Embed(title="🤲 Chat Begging", color=KamEmbeds.PURPLE)
        
        if random.random() < success_chance:
            earnings = random.randint(min_reward, max_reward)
            multiplier = self.cog.get_multiplier(interaction.user)
            earnings = int(earnings * multiplier)
            
            await self.cog.bot.db.execute(
                "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
                (earnings, self.user.id, interaction.guild.id)
            )
            await self.cog.bot.db.commit()
            
            multiplier_text = f" *(Includes a {multiplier}x Subscriber multiplier!)*" if multiplier > 1.0 else ""
            msg = random.choice(success_msgs).format(amount=earnings)
            embed.description = f"**{target_name}** {msg}{multiplier_text}"
            embed.color = KamEmbeds.GREEN
        else:
            msg = random.choice(fail_msgs)
            embed.description = f"**{target_name}** {msg}"
            embed.color = KamEmbeds.RED
            
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Beg KAMFAM Members", style=discord.ButtonStyle.success, emoji="💬")
    async def btn_chat(self, interaction: discord.Interaction, button: discord.ui.Button):
        success_msgs = [
            "tossed you **{amount} Topics** so you would stop mic-spamming in lounge.",
            "felt generous and donated **{amount} Topics** from their active balance pool.",
            "shared their chat participation bonus and gave you **{amount} Topics**."
        ]
        fail_msgs = [
            "ignored you and kept discussing Kam's latest Dead by Daylight gen-rush loop.",
            "told you to go earn some real points by watching streams.",
            "reported you to the moderators for spamming in chat."
        ]
        await self.process_beg(interaction, "The KAMFAM", 0.80, 10, 40, success_msgs, fail_msgs)

    @discord.ui.button(label="Beg KamDaTopic", style=discord.ButtonStyle.primary, emoji="🎙️")
    async def btn_streamer(self, interaction: discord.Interaction, button: discord.ui.Button):
        success_msgs = [
            "noticed your request after a clutch Search & Destroy match and gifted you **{amount} Topics**!",
            "said 'Here you go!' during a Marvel Rivals lobby break and manually credited you **{amount} Topics**.",
            "was laughing at a funny DBD survivor escape and threw **{amount} Topics** your way!",
            "was in a great mood after a massive sub train and gifted you **{amount} Topics**!"
        ]
        fail_msgs = [
            "completely missed your message while fighting off a full team in Call of Duty.",
            "got looped in Dead by Daylight and raged, completely ignoring your begging.",
            "was too busy testing team synergy in Marvel Rivals to notice your message.",
            "said 'No handouts here, earn it by watch-time or clip editing!'"
        ]
        await self.process_beg(interaction, "KamDaTopic", 0.40, 50, 150, success_msgs, fail_msgs)


SHIFTS = {
    "cod_clutch": {
        "title": "CoD Clutch Editor",
        "emoji": "🎬",
        "description": "Edit Kam's Call of Duty high-kill lobbies. (Safe)",
        "scenario": "KamDaTopic just pulled off a ridiculous sniper team wipe in Search & Destroy! How do you want to edit the clip to make it go viral on TikTok?",
        "choices": [
            {
                "btn_label": "Fast Cuts & Hype Phonk",
                "outcome": "great",
                "min_pay": 80,
                "max_pay": 120,
                "result_desc": "The phonk edit went viral on TikTok! The chat is spamming W clips. Kam tipped you a bonus."
            },
            {
                "btn_label": "Meme FX & Reactions",
                "outcome": "minor",
                "min_pay": 50,
                "max_pay": 75,
                "result_desc": "The meme edit did okay, getting some laughs in chat, but didn't blow up as much as expected."
            },
            {
                "btn_label": "Unedited Raw Footage",
                "outcome": "fail",
                "min_pay": 20,
                "max_pay": 35,
                "result_desc": "The raw video was too long and had poor quality. The chat called it 'mid'."
            }
        ]
    },
    "dbd_loop": {
        "title": "DBD Gen Rush Specialist",
        "emoji": "🩸",
        "description": "Loop the killer and complete generators. (Medium)",
        "scenario": "The Killer is heading directly towards the final generator. You need to loop them to buy time for the team. How do you loop?",
        "choices": [
            {
                "btn_label": "Shack Loop & Pallet Stun",
                "outcome": "great",
                "min_pay": 130,
                "max_pay": 180,
                "result_desc": "You executed a flawless shack loop, got the pallet stun, and allowed the team to pop the last gen. Absolute W!"
            },
            {
                "btn_label": "Run in Open Fields",
                "outcome": "minor",
                "min_pay": 70,
                "max_pay": 100,
                "result_desc": "You ran out in the open. The killer caught up quickly, but you managed to waste enough of their time."
            },
            {
                "btn_label": "Hide in a Locker",
                "outcome": "fail",
                "min_pay": 0,
                "max_pay": 0,
                "result_desc": "The killer heard you go in and grabbed you straight out of the locker. The team got wiped shortly after."
            }
        ]
    },
    "rivals_meta": {
        "title": "Marvel Rivals Analyst",
        "emoji": "🦸",
        "description": "Design synergistic team comps. (Risky)",
        "scenario": "Kam is setting up a team for a custom Marvel Rivals tournament. Which combo strategy do you pitch him?",
        "choices": [
            {
                "btn_label": "Spider-Man & Iron Man synergy",
                "outcome": "great",
                "min_pay": 220,
                "max_pay": 300,
                "result_desc": "The aerial combo strategy dominated! Kam FAM took 1st place in the lobby. Exceptional analysis!"
            },
            {
                "btn_label": "Hulk & Groot frontline",
                "outcome": "minor",
                "min_pay": 120,
                "max_pay": 180,
                "result_desc": "The double-tank setup was super tanky and won point holds, but lacked overall team damage."
            },
            {
                "btn_label": "Solo DPS DPS team",
                "outcome": "fail",
                "min_pay": 0,
                "max_pay": 0,
                "result_desc": "Without tanks or supports, the squad got folded instantly. Kam was not happy."
            }
        ]
    },
    "new_releases": {
        "title": "Upcoming Game scout",
        "emoji": "🎮",
        "description": "Research up-and-coming hyped games. (High Risk)",
        "scenario": "You're scouting upcoming releases to find the next big stream title for Kam. Which game do you suggest he plays?",
        "choices": [
            {
                "btn_label": "Next-Gen Open World Beta",
                "outcome": "great",
                "min_pay": 350,
                "max_pay": 450,
                "result_desc": "The beta stream was a massive hit! Viewers peaked and sub goals were smashed. Exceptional choice!"
            },
            {
                "btn_label": "Indie Co-op horror",
                "outcome": "minor",
                "min_pay": 150,
                "max_pay": 250,
                "result_desc": "The game was funny and spooky, drawing a solid chat vibe, though it didn't hit main trends."
            },
            {
                "btn_label": "Mobile Port RPG",
                "outcome": "fail",
                "min_pay": 0,
                "max_pay": 0,
                "result_desc": "The game was full of bugs and microtransactions. Chat spammed L, and Kam switched back to CoD."
            }
        ]
    },
    "mod_duty": {
        "title": "KAMFAM Chat Moderator",
        "emoji": "🛡️",
        "description": "Moderate toxic chatters during tournaments. (Medium)",
        "scenario": "A toxic user is spamming hate speech and backseat gaming advice during a high-stakes CoD customs lobby. How do you handle them?",
        "choices": [
            {
                "btn_label": "Permanent Ban & Clear",
                "outcome": "great",
                "min_pay": 180,
                "max_pay": 250,
                "result_desc": "You banned the toxic user instantly and purged their logs. The vibe returned to normal, allowing Kam to stay focused."
            },
            {
                "btn_label": "Mute for 1 Hour",
                "outcome": "minor",
                "min_pay": 90,
                "max_pay": 140,
                "result_desc": "You timed them out for an hour. They calmed down later, though they sent some passive-aggressive emotes upon return."
            },
            {
                "btn_label": "Argue in Chat",
                "outcome": "fail",
                "min_pay": 0,
                "max_pay": 0,
                "result_desc": "You started arguing with them. The chat became a spam war, distracting Kam, causing him to lose his gulag match."
            }
        ]
    },
    "tech_support": {
        "title": "OBS Tech Support",
        "emoji": "💻",
        "description": "Troubleshoot stream lag and stream quality. (Safe)",
        "scenario": "Kam's streaming software is warning of overloaded encoder frames while playing Marvel Rivals. What's your play?",
        "choices": [
            {
                "btn_label": "NVENC Encode & Bitrate Cap",
                "outcome": "great",
                "min_pay": 120,
                "max_pay": 150,
                "result_desc": "You switched encoder to GPU NVENC and capped bitrate. The stream turned crystal clear and frame rates stabilized!"
            },
            {
                "btn_label": "Restart OBS Studio",
                "outcome": "minor",
                "min_pay": 80,
                "max_pay": 110,
                "result_desc": "Restarting fixed the issue temporarily, but the lag returned once action-heavy team fights started."
            },
            {
                "btn_label": "Raise output resolution",
                "outcome": "fail",
                "min_pay": 30,
                "max_pay": 50,
                "result_desc": "Raising resolution overloaded the system, causing the stream to freeze completely."
            }
        ]
    }
}


class WorkChallengeButton(discord.ui.Button):
    def __init__(self, label, style, custom_id, job_key, choice_idx):
        super().__init__(label=label, style=style, custom_id=custom_id)
        self.job_key = job_key
        self.choice_idx = choice_idx

    async def callback(self, interaction: discord.Interaction):
        for child in self.view.children:
            child.disabled = True
        
        view = self.view
        cog = view.cog
        user = view.user
        job = SHIFTS[self.job_key]
        choice = job["choices"][self.choice_idx]
        
        outcome = choice["outcome"]
        min_pay = choice["min_pay"]
        max_pay = choice["max_pay"]
        earnings = random.randint(min_pay, max_pay)
        
        multiplier = cog.get_multiplier(interaction.user)
        earnings = int(earnings * multiplier)
        
        if earnings > 0:
            await cog.bot.db.execute(
                "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
                (earnings, user.id, interaction.guild.id)
            )
            await cog.bot.db.commit()
            
        embed = discord.Embed(title=f"💼 Shift Outcome: {job['title']}", color=KamEmbeds.GREEN if outcome != "fail" else KamEmbeds.RED)
        
        multiplier_text = f" *(Includes a {multiplier}x Subscriber multiplier!)*" if multiplier > 1.0 else ""
        if outcome == "great":
            embed.description = f"🌟 **Great Success!**\n{choice['result_desc']}\n\nYou earned **{earnings} Topics**!{multiplier_text}"
        elif outcome == "minor":
            embed.description = f"👍 **Minor Success**\n{choice['result_desc']}\n\nYou earned **{earnings} Topics**.{multiplier_text}"
        else:
            embed.description = f"❌ **Failure**\n{choice['result_desc']}\n\nYou earned **0 Topics**."
            
        embed.set_footer(text="Shift completed. Cooldown active.")
        await interaction.response.edit_message(embed=embed, view=view)


class WorkDropdown(discord.ui.Select):
    def __init__(self, cog):
        self.cog = cog
        options = []
        for key, job in SHIFTS.items():
            options.append(discord.SelectOption(
                label=job["title"],
                description=job["description"],
                emoji=job["emoji"],
                value=key
            ))
        super().__init__(placeholder="Choose a work shift...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        job_key = self.values[0]
        job = SHIFTS[job_key]
        
        embed = discord.Embed(
            title=f"💼 Job Active: {job['title']}",
            description=f"**Scenario:**\n{job['scenario']}\n\nChoose how you want to handle this scenario to complete your shift!",
            color=KamEmbeds.GOLD
        )
        
        self.view.clear_items()
        
        # Shuffle choice indices
        indices = [0, 1, 2]
        random.shuffle(indices)
        
        for idx in indices:
            choice = job["choices"][idx]
            self.view.add_item(WorkChallengeButton(
                label=choice["btn_label"],
                style=discord.ButtonStyle.blurple,
                custom_id=f"work_{job_key}_{idx}",
                job_key=job_key,
                choice_idx=idx
            ))
            
        await interaction.response.edit_message(embed=embed, view=self.view)


class WorkView(discord.ui.View):
    def __init__(self, cog, user):
        super().__init__(timeout=60)
        self.cog = cog
        self.user = user
        self.add_item(WorkDropdown(cog))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.user:
            await interaction.response.send_message("This isn't your work session!", ephemeral=True)
            return False
        return True


class Economy(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.chat_cooldowns = {} # { (user_id, guild_id): timestamp }

    def get_multiplier(self, member) -> float:
        if not isinstance(member, discord.Member):
            return 1.0
        for role in member.roles:
            role_name = role.name.lower()
            if "subscriber" in role_name or "sub" == role_name or "fam" in role_name:
                return 1.5
        return 1.0

    async def get_user_db(self, user_id, guild_id):
        async with self.bot.db.execute("SELECT pledges, bank, level, xp, last_daily, last_weekly, daily_streak FROM users WHERE user_id = ? AND guild_id = ?", (user_id, guild_id)) as cursor:
            row = await cursor.fetchone()
            
        if not row:
            await self.bot.db.execute("INSERT INTO users (user_id, guild_id, pledges, bank, level, xp) VALUES (?, ?, 0, 0, 1, 0)", (user_id, guild_id))
            await self.bot.db.commit()
            return 0, 0, 1, 0, None, None, 0
        return row

    @commands.hybrid_command(name="balance", aliases=["bal"], description="Check your Topics balances.")
    async def balance(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        if member.bot:
            await ctx.send("Bots do not have balances.", ephemeral=True)
            return

        pledges, bank, level, xp, _, _, _ = await self.get_user_db(member.id, ctx.guild.id)
        
        embed = discord.Embed(title=f"💳 Balance: {member.display_name}", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="Wallet 🪙", value=f"{pledges:,} Topics", inline=True)
        embed.add_field(name="Bank 🏦", value=f"{bank:,} Topics", inline=True)
        embed.add_field(name="Level 📈", value=f"Level {level} (XP: {xp}/{level*500})", inline=True)
        embed.add_field(name="Net Worth 💰", value=f"{pledges + bank:,} Topics", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="deposit", aliases=["dep"], description="Deposit Topics from your wallet into the bank.")
    async def deposit(self, ctx, amount: str):
        pledges, bank, _, _, _, _, _ = await self.get_user_db(ctx.author.id, ctx.guild.id)
        
        if amount.lower() == "all":
            deposit_amount = pledges
        else:
            try:
                deposit_amount = int(amount)
            except ValueError:
                await ctx.send("Please provide a valid number or 'all'.", ephemeral=True)
                return

        if deposit_amount <= 0:
            await ctx.send("Deposit amount must be greater than zero.", ephemeral=True)
            return
        if deposit_amount > pledges:
            await ctx.send("You don't have enough Topics in your wallet.", ephemeral=True)
            return

        await self.bot.db.execute(
            "UPDATE users SET pledges = pledges - ?, bank = bank + ? WHERE user_id = ? AND guild_id = ?",
            (deposit_amount, deposit_amount, ctx.author.id, ctx.guild.id)
        )
        await self.bot.db.commit()
        
        await ctx.send(embed=KamEmbeds.success("Deposited Topics", f"Successfully deposited **{deposit_amount:,} Topics** into your bank."))

    @commands.hybrid_command(name="withdraw", aliases=["with"], description="Withdraw Topics from the bank into your wallet.")
    async def withdraw(self, ctx, amount: str):
        pledges, bank, _, _, _, _, _ = await self.get_user_db(ctx.author.id, ctx.guild.id)
        
        if amount.lower() == "all":
            withdraw_amount = bank
        else:
            try:
                withdraw_amount = int(amount)
            except ValueError:
                await ctx.send("Please provide a valid number or 'all'.", ephemeral=True)
                return

        if withdraw_amount <= 0:
            await ctx.send("Withdrawal amount must be greater than zero.", ephemeral=True)
            return
        if withdraw_amount > bank:
            await ctx.send("You don't have enough Topics in the bank.", ephemeral=True)
            return

        await self.bot.db.execute(
            "UPDATE users SET pledges = pledges + ?, bank = bank - ? WHERE user_id = ? AND guild_id = ?",
            (withdraw_amount, withdraw_amount, ctx.author.id, ctx.guild.id)
        )
        await self.bot.db.commit()
        
        await ctx.send(embed=KamEmbeds.success("Withdrew Topics", f"Successfully withdrew **{withdraw_amount:,} Topics** from your bank."))

    @commands.hybrid_command(name="daily", description="Claim your daily loyalty Topics.")
    @commands.cooldown(1, 86400, commands.BucketType.user)
    async def daily(self, ctx):
        today = datetime.date.today().isoformat()
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        
        pledges, bank, level, xp, last_daily, _, streak = await self.get_user_db(ctx.author.id, ctx.guild.id)
        
        if last_daily == today:
            await ctx.send("You have already claimed your daily reward today!", ephemeral=True)
            ctx.command.reset_cooldown(ctx)
            return
            
        if last_daily == yesterday:
            streak += 1
        else:
            streak = 1
            
        base_reward = 250
        streak_bonus = min(streak, 7) * 50
        level_bonus = level * 10
        total_reward = base_reward + streak_bonus + level_bonus
        
        multiplier = self.get_multiplier(ctx.author)
        total_reward = int(total_reward * multiplier)
        
        await self.bot.db.execute(
            "UPDATE users SET pledges = pledges + ?, last_daily = ?, daily_streak = ? WHERE user_id = ? AND guild_id = ?",
            (total_reward, today, streak, ctx.author.id, ctx.guild.id)
        )
        await self.bot.db.commit()
        
        embed = discord.Embed(title="🎁 Daily Reward Claimed", color=KamEmbeds.GOLD)
        embed.set_thumbnail(url=ctx.author.display_avatar.url)
        embed.description = f"You received your daily loyalty reward of **{total_reward} Topics**!"
        if multiplier > 1.0:
            embed.description += f"\n*(Includes a {multiplier}x Subscriber multiplier!)*"
        embed.add_field(name="Base Reward 🪙", value=f"{base_reward} Topics", inline=True)
        embed.add_field(name="Streak Bonus 🔥", value=f"{streak_bonus} Topics (Streak: {streak} days)", inline=True)
        embed.add_field(name="Level Bonus 📈", value=f"{level_bonus} Topics", inline=True)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="weekly", description="Claim your weekly loyalty Topics.")
    @commands.cooldown(1, 604800, commands.BucketType.user)
    async def weekly(self, ctx):
        today_date = datetime.date.today()
        today = today_date.isoformat()
        
        pledges, bank, level, xp, _, last_weekly, _ = await self.get_user_db(ctx.author.id, ctx.guild.id)
        
        if last_weekly:
            last_weekly_date = datetime.date.fromisoformat(last_weekly)
            if (today_date - last_weekly_date).days < 7:
                await ctx.send("You have already claimed your weekly reward this week!", ephemeral=True)
                ctx.command.reset_cooldown(ctx)
                return

        reward = 1500 + (level * 50)
        
        multiplier = self.get_multiplier(ctx.author)
        reward = int(reward * multiplier)
        
        await self.bot.db.execute(
            "UPDATE users SET pledges = pledges + ?, last_weekly = ? WHERE user_id = ? AND guild_id = ?",
            (reward, today, ctx.author.id, ctx.guild.id)
        )
        await self.bot.db.commit()
        
        embed_desc = f"Successfully claimed your weekly reward of **{reward:,} Topics**!"
        if multiplier > 1.0:
            embed_desc += f"\n*(Includes a {multiplier}x Subscriber multiplier!)*"
        await ctx.send(embed=KamEmbeds.success("Weekly Reward Claimed", embed_desc))

    @commands.hybrid_command(name="work", description="Perform a shift for the community to earn Topics.")
    @commands.cooldown(1, 1800, commands.BucketType.user)
    async def work(self, ctx):
        embed = discord.Embed(
            title="💼 Community Work Board",
            description="Select a community project to help out with. Safer tasks yield steady Topics, while risky or meta tasks can payout more but may fail!",
            color=KamEmbeds.PURPLE
        )
        view = WorkView(self, ctx.author)
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="beg", description="Beg the chat or KamDaTopic for Topics.")
    @commands.cooldown(1, 300, commands.BucketType.user)
    async def beg(self, ctx):
        embed = discord.Embed(
            title="🤲 Ask For Support",
            description="Who would you like to request Topics from?",
            color=KamEmbeds.PURPLE
        )
        view = BegView(self, ctx.author)
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="rob", description="Attempt to steal Topics from another user's wallet.")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def rob(self, ctx, target: discord.Member):
        if target.bot or target == ctx.author:
            await ctx.send("You cannot rob this user.", ephemeral=True)
            ctx.command.reset_cooldown(ctx)
            return

        # Fetch wallet balances
        author_pledges, _, _, _, _, _, _ = await self.get_user_db(ctx.author.id, ctx.guild.id)
        target_pledges, _, _, _, _, _, _ = await self.get_user_db(target.id, ctx.guild.id)

        if target_pledges < 100:
            await ctx.send(f"❌ {target.display_name} has less than 100 Topics. They are too broke to rob!", ephemeral=True)
            ctx.command.reset_cooldown(ctx)
            return

        if random.random() < 0.40:  # 40% Success rate
            amount = random.randint(50, int(target_pledges * 0.4))
            await self.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (amount, target.id, ctx.guild.id))
            await self.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (amount, ctx.author.id, ctx.guild.id))
            await self.bot.db.commit()
            
            await ctx.send(embed=KamEmbeds.success(
                "Successful Robbery! 🥷",
                f"You snuck in and stole **{amount:,} Topics** from {target.mention}'s wallet!"
            ))
        else:
            penalty = random.randint(50, 200)
            penalty_applied = min(penalty, author_pledges)
            if penalty_applied > 0:
                await self.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (penalty_applied, ctx.author.id, ctx.guild.id))
                await self.bot.db.commit()
            
            await ctx.send(embed=KamEmbeds.error(
                "Caught Red-Handed! 🚨",
                f"You were caught attempting to rob {target.mention}!\nYou paid a fine of **{penalty_applied:,} Topics** to the moderators."
            ))

    @commands.hybrid_command(name="pay", aliases=["givepoints"], description="Transfer Topics to another user.")
    async def pay(self, ctx, member: discord.Member, amount: int):
        if amount <= 0:
            await ctx.send("Transfer amount must be positive.", ephemeral=True)
            return
        if member.bot or member == ctx.author:
            await ctx.send("Invalid recipient.", ephemeral=True)
            return

        author_pledges, _, _, _, _, _, _ = await self.get_user_db(ctx.author.id, ctx.guild.id)
        if author_pledges < amount:
            await ctx.send("You do not have enough Topics in your wallet.", ephemeral=True)
            return

        # Ensure target user exists
        await self.get_user_db(member.id, ctx.guild.id)

        await self.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (amount, ctx.author.id, ctx.guild.id))
        await self.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (amount, member.id, ctx.guild.id))
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Transfer Complete",
            f"Successfully sent **{amount:,} Topics** to {member.mention}."
        ))

    @commands.hybrid_command(name="leaderboard", aliases=["lb"], description="View the server leaderboards.")
    async def leaderboard(self, ctx):
        view = LeaderboardView(self, ctx.guild, ctx.author)
        rows, total_pages, stat_name, format_str, offset = await view.get_data()
        
        embed = discord.Embed(title="💰 Richest Topics Leaders", color=KamEmbeds.PURPLE)
        
        if not rows:
            embed.description = "No data available."
        else:
            for i, row in enumerate(rows, 1):
                rank = offset + i
                user_id = row[0]
                val = row[1]
                
                member = ctx.guild.get_member(user_id)
                name = member.display_name if member else f"User ID {user_id}"
                
                prefix = ""
                if rank == 1: prefix = "🥇 "
                elif rank == 2: prefix = "🥈 "
                elif rank == 3: prefix = "🥉 "
                else: prefix = f"#{rank} "
                
                val_str = format_str.format(val=val)
                embed.add_field(name=f"{prefix}{name}", value=f"**{stat_name}:** {val_str}", inline=False)
                
        embed.set_footer(text=f"Page 1/{total_pages} | Requested by {ctx.author.display_name}")
        await ctx.send(embed=embed, view=view)

    # Admin economy tools
    @commands.hybrid_command(name="addtopics", description="Admin: Add Topics to a user.")
    @commands.has_permissions(administrator=True)
    async def addtopics(self, ctx, member: discord.Member, amount: int):
        if amount <= 0:
            await ctx.send("Amount must be positive.", ephemeral=True)
            return
            
        await self.get_user_db(member.id, ctx.guild.id)
        await self.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (amount, member.id, ctx.guild.id))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Topics Added", f"Added **{amount:,} Topics** to {member.mention}'s wallet."))

    @commands.hybrid_command(name="removetopics", description="Admin: Remove Topics from a user.")
    @commands.has_permissions(administrator=True)
    async def removetopics(self, ctx, member: discord.Member, amount: int):
        if amount <= 0:
            await ctx.send("Amount must be positive.", ephemeral=True)
            return
            
        pledges, _, _, _, _, _, _ = await self.get_user_db(member.id, ctx.guild.id)
        deduct = min(amount, pledges)
        
        await self.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (deduct, member.id, ctx.guild.id))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Topics Removed", f"Removed **{deduct:,} Topics** from {member.mention}'s wallet."))

async def setup(bot):
    await bot.add_cog(Economy(bot))
