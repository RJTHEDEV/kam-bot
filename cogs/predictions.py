import discord
from discord.ext import commands
import json
import random
from utils.embeds import KamEmbeds

class Predictions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Create database tables
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER,
                question TEXT,
                options TEXT,
                status TEXT, -- 'open', 'locked', 'resolved', 'refunded'
                winner TEXT,
                total_pot INTEGER DEFAULT 0
            )
        ''')
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS prediction_bets (
                prediction_id INTEGER,
                user_id INTEGER,
                option TEXT,
                amount INTEGER,
                guild_id INTEGER,
                FOREIGN KEY (prediction_id) REFERENCES predictions(id) ON DELETE CASCADE
            )
        ''')
        await self.bot.db.commit()

    @commands.hybrid_group(name="predict", invoke_without_command=True, description="Bet on stream events using Topics.")
    async def predict_group(self, ctx):
        await ctx.send("Use `/predict status`, `/predict bet <option> <amount>`, or administrator setup commands.", ephemeral=True)

    @predict_group.command(name="open", description="Open a new prediction event.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def open_predict(self, ctx, question: str, options: str):
        # check if active prediction already exists
        async with self.bot.db.execute(
            "SELECT id FROM predictions WHERE guild_id = ? AND status IN ('open', 'locked')", 
            (ctx.guild.id,)
        ) as cursor:
            if await cursor.fetchone():
                await ctx.send(embed=KamEmbeds.error("Prediction Active", "There is already an active prediction in this server! Resolve it before opening a new one."), ephemeral=True)
                return

        # Parse options
        opt_list = [o.strip() for o in options.split(",") if o.strip()]
        if len(opt_list) < 2:
            await ctx.send(embed=KamEmbeds.error("Invalid Options", "You must provide at least 2 options separated by commas (e.g., 'Yes, No')."), ephemeral=True)
            return

        # Insert prediction
        await self.bot.db.execute(
            "INSERT INTO predictions (guild_id, question, options, status) VALUES (?, ?, ?, ?)",
            (ctx.guild.id, question, json.dumps(opt_list), "open")
        )
        await self.bot.db.commit()

        embed = discord.Embed(
            title="🗳️ New Prediction Opened!",
            description=f"**{question}**\n\n**Options to bet on:**\n" + "\n".join(f"🔹 `{opt}`" for opt in opt_list),
            color=KamEmbeds.GOLD
        )
        embed.set_footer(text="Use /predict bet <option> <amount> to join!")
        await ctx.send(embed=embed)

    @predict_group.command(name="status", description="Check the status of the current active prediction.")
    async def predict_status(self, ctx):
        async with self.bot.db.execute(
            "SELECT id, question, options, status, total_pot FROM predictions WHERE guild_id = ? AND status IN ('open', 'locked')", 
            (ctx.guild.id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await ctx.send(embed=KamEmbeds.error("No Active Prediction", "There are no active predictions running right now. Stay tuned!"), ephemeral=True)
            return

        pred_id, question, options_raw, status, total_pot = row
        options = json.loads(options_raw)

        # Get bets summary
        bets_summary = {}
        for opt in options:
            bets_summary[opt] = {"total": 0, "count": 0}

        async with self.bot.db.execute(
            "SELECT option, SUM(amount), COUNT(user_id) FROM prediction_bets WHERE prediction_id = ? GROUP BY option",
            (pred_id,)
        ) as cursor:
            async for r in cursor:
                opt, total_amt, user_cnt = r
                if opt in bets_summary:
                    bets_summary[opt] = {"total": total_amt, "count": user_cnt}

        embed = discord.Embed(
            title=f"🗳️ Prediction Status: {status.capitalize()}",
            description=f"**{question}**",
            color=KamEmbeds.PURPLE
        )
        embed.add_field(name="💰 Total Pot", value=f"**{total_pot:,} Topics**", inline=False)

        for opt, stats in bets_summary.items():
            percentage = (stats['total'] / total_pot * 100) if total_pot > 0 else 0
            embed.add_field(
                name=f"Option: {opt}",
                value=f"• Total Bets: **{stats['total']:,} Topics** ({percentage:.1f}%)\n• Betters: **{stats['count']}**",
                inline=True
            )

        embed.set_footer(text=f"ID: {pred_id} | Status: {status.upper()}")
        await ctx.send(embed=embed)

    @predict_group.command(name="lock", description="Lock the active prediction (disables betting).")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def lock_predict(self, ctx):
        async with self.bot.db.execute(
            "SELECT id, question FROM predictions WHERE guild_id = ? AND status = 'open'", 
            (ctx.guild.id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await ctx.send(embed=KamEmbeds.error("Cannot Lock", "No open prediction found. It may already be locked or resolved."), ephemeral=True)
            return

        pred_id, question = row
        await self.bot.db.execute("UPDATE predictions SET status = 'locked' WHERE id = ?", (pred_id,))
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success("Prediction Locked 🔒", f"Bets are now closed for:\n**{question}**\n\nWaiting for stream results..."))

    @predict_group.command(name="bet", description="Place a bet on an active prediction.")
    async def bet_predict(self, ctx, option: str, amount: int):
        if amount <= 0:
            await ctx.send(embed=KamEmbeds.error("Invalid Amount", "Your bet amount must be greater than 0."), ephemeral=True)
            return

        # Check user's balance
        async with self.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (ctx.author.id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()
        if not row or row[0] < amount:
            await ctx.send(embed=KamEmbeds.error("Not Enough Topics", "You don't have enough Topics in your wallet to place this bet."), ephemeral=True)
            return

        # Find active prediction
        async with self.bot.db.execute(
            "SELECT id, options, status FROM predictions WHERE guild_id = ? AND status = 'open'", 
            (ctx.guild.id,)
        ) as cursor:
            pred_row = await cursor.fetchone()

        if not pred_row:
            await ctx.send(embed=KamEmbeds.error("No Open Predictions", "There are no predictions open for betting right now."), ephemeral=True)
            return

        pred_id, options_raw, status = pred_row
        options = json.loads(options_raw)

        # Standardize option comparison
        matched_option = None
        for opt in options:
            if opt.lower() == option.lower():
                matched_option = opt
                break

        if not matched_option:
            await ctx.send(embed=KamEmbeds.error("Invalid Option", f"That option does not exist. Choose from: {', '.join(options)}"), ephemeral=True)
            return

        # Place or update bet
        async with self.bot.db.execute(
            "SELECT amount FROM prediction_bets WHERE prediction_id = ? AND user_id = ? AND option = ?", 
            (pred_id, ctx.author.id, matched_option)
        ) as cursor:
            existing_bet_row = await cursor.fetchone()

        # Deduct topics from user wallet
        await self.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (amount, ctx.author.id, ctx.guild.id))

        if existing_bet_row:
            await self.bot.db.execute(
                "UPDATE prediction_bets SET amount = amount + ? WHERE prediction_id = ? AND user_id = ? AND option = ?",
                (amount, pred_id, ctx.author.id, matched_option)
            )
        else:
            await self.bot.db.execute(
                "INSERT INTO prediction_bets (prediction_id, user_id, option, amount, guild_id) VALUES (?, ?, ?, ?, ?)",
                (pred_id, ctx.author.id, matched_option, amount, ctx.guild.id)
            )

        # Update total pot in predictions
        await self.bot.db.execute("UPDATE predictions SET total_pot = total_pot + ? WHERE id = ?", (amount, pred_id))
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Bet Placed!",
            f"You successfully bet **{amount:,} Topics** on **`{matched_option}`**!"
        ))

    @predict_group.command(name="resolve", description="Resolve the prediction and award payouts.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def resolve_predict(self, ctx, winning_option: str):
        async with self.bot.db.execute(
            "SELECT id, question, options, total_pot, status FROM predictions WHERE guild_id = ? AND status IN ('open', 'locked')", 
            (ctx.guild.id,)
        ) as cursor:
            pred_row = await cursor.fetchone()

        if not pred_row:
            await ctx.send(embed=KamEmbeds.error("Cannot Resolve", "No active prediction found to resolve."), ephemeral=True)
            return

        pred_id, question, options_raw, total_pot, status = pred_row
        options = json.loads(options_raw)

        # Standardize option comparison
        matched_option = None
        for opt in options:
            if opt.lower() == winning_option.lower():
                matched_option = opt
                break

        if not matched_option:
            await ctx.send(embed=KamEmbeds.error("Invalid Option", f"That option does not exist. Choose from: {', '.join(options)}"), ephemeral=True)
            return

        # Fetch winning bets
        async with self.bot.db.execute(
            "SELECT SUM(amount) FROM prediction_bets WHERE prediction_id = ? AND option = ?", 
            (pred_id, matched_option)
        ) as cursor:
            winning_total_row = await cursor.fetchone()
            winning_total = winning_total_row[0] if winning_total_row and winning_total_row[0] else 0

        # Calculate payouts
        winners_count = 0
        if winning_total > 0:
            # Pay out winners proportionally
            async with self.bot.db.execute(
                "SELECT user_id, amount FROM prediction_bets WHERE prediction_id = ? AND option = ?", 
                (pred_id, matched_option)
            ) as cursor:
                async for user_id, bet_amt in cursor:
                    share = int(bet_amt * (total_pot / winning_total))
                    # Ensure user exists in users table first
                    async with self.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (user_id, ctx.guild.id)) as u_cur:
                        if await u_cur.fetchone():
                            await self.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (share, user_id, ctx.guild.id))
                    winners_count += 1

        # Mark as resolved
        await self.bot.db.execute("UPDATE predictions SET status = 'resolved', winner = ? WHERE id = ?", (matched_option, pred_id))
        await self.bot.db.commit()

        embed = discord.Embed(
            title="🗳️ Prediction Resolved!",
            description=f"**{question}**\n\n🏆 Winning Option: **`{matched_option}`**\n💰 Total Distributed: **{total_pot:,} Topics**\n👥 Winning Betters Paid: **{winners_count}**",
            color=KamEmbeds.GREEN
        )
        await ctx.send(embed=embed)

    @predict_group.command(name="refund", description="Cancel the current active prediction and refund all betters.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def refund_predict(self, ctx):
        async with self.bot.db.execute(
            "SELECT id, question FROM predictions WHERE guild_id = ? AND status IN ('open', 'locked')", 
            (ctx.guild.id,)
        ) as cursor:
            pred_row = await cursor.fetchone()

        if not pred_row:
            await ctx.send(embed=KamEmbeds.error("Cannot Refund", "No active prediction found to refund."), ephemeral=True)
            return

        pred_id, question = pred_row

        # Refund all betters
        refund_count = 0
        async with self.bot.db.execute("SELECT user_id, amount FROM prediction_bets WHERE prediction_id = ?", (pred_id,)) as cursor:
            async for user_id, amount in cursor:
                # Add topics back
                await self.bot.db.execute(
                    "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", 
                    (amount, user_id, ctx.guild.id)
                )
                refund_count += 1

        # Mark as refunded
        await self.bot.db.execute("UPDATE predictions SET status = 'refunded' WHERE id = ?", (pred_id,))
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Prediction Cancelled & Refunded 💸",
            f"The prediction:\n**{question}**\nhas been cancelled. Refunded **{refund_count} bets**."
        ))

async def setup(bot):
    await bot.add_cog(Predictions(bot))
