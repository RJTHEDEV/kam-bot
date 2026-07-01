import discord
from discord.ext import commands
import datetime
from utils.embeds import KamEmbeds

class ChallengeResponseView(discord.ui.View):
    def __init__(self, cog, challenge_id):
        super().__init__(timeout=300) # 5 minute response window
        self.cog = cog
        self.challenge_id = challenge_id

    async def on_timeout(self):
        # Auto-decline on timeout
        async with self.cog.bot.db.execute("SELECT status, challenger_id, wager, guild_id FROM challenges WHERE id = ?", (self.challenge_id,)) as cursor:
            row = await cursor.fetchone()
        if row and row[0] == "pending":
            status, challenger_id, wager, guild_id = row
            # Refund challenger
            await self.cog.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (wager, challenger_id, guild_id))
            await self.cog.bot.db.execute("UPDATE challenges SET status = 'cancelled' WHERE id = ?", (self.challenge_id,))
            await self.cog.bot.db.commit()

    @discord.ui.button(label="Accept 🤝", style=discord.ButtonStyle.success, custom_id="challenge_accept")
    async def btn_accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Fetch challenge details
        async with self.cog.bot.db.execute(
            "SELECT challenger_id, opponent_id, wager, status, game FROM challenges WHERE id = ?", 
            (self.challenge_id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await interaction.response.send_message("Challenge not found.", ephemeral=True)
            return

        challenger_id, opponent_id, wager, status, game = row

        if interaction.user.id != opponent_id:
            await interaction.response.send_message("You are not the opponent in this challenge!", ephemeral=True)
            return

        if status != "pending":
            await interaction.response.send_message("This challenge is no longer pending.", ephemeral=True)
            return

        # Check opponent balance
        async with self.cog.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (opponent_id, interaction.guild.id)) as cursor:
            opp_row = await cursor.fetchone()

        if not opp_row or opp_row[0] < wager:
            await interaction.response.send_message("You do not have enough Topics in your wallet to accept this wager!", ephemeral=True)
            return

        # Deduct wager from opponent and activate challenge
        await self.cog.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (wager, opponent_id, interaction.guild.id))
        accepted_at = datetime.datetime.now().isoformat()
        await self.cog.bot.db.execute(
            "UPDATE challenges SET status = 'active', accepted_at = ? WHERE id = ?", 
            (accepted_at, self.challenge_id)
        )
        await self.cog.bot.db.commit()

        # Disable buttons
        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)

        challenger = interaction.guild.get_member(challenger_id)
        challenger_mention = challenger.mention if challenger else f"User ID: {challenger_id}"

        embed = discord.Embed(
            title="⚔️ Challenge Accepted!",
            description=f"The match between {challenger_mention} and {interaction.user.mention} is now **ACTIVE**!\n\n"
                        f"🎮 **Game:** {game}\n"
                        f"🪙 **Escrow Wager:** **{wager * 2:,} Topics** total ({wager:,} each)\n\n"
                        f"Once the match is complete, either player should run `/challenge report` to submit results.",
            color=KamEmbeds.GOLD
        )
        await interaction.response.send_message(embed=embed)

    @discord.ui.button(label="Decline ❌", style=discord.ButtonStyle.danger, custom_id="challenge_decline")
    async def btn_decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        async with self.cog.bot.db.execute(
            "SELECT challenger_id, opponent_id, wager, status FROM challenges WHERE id = ?", 
            (self.challenge_id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await interaction.response.send_message("Challenge not found.", ephemeral=True)
            return

        challenger_id, opponent_id, wager, status = row

        if interaction.user.id != opponent_id and interaction.user.id != challenger_id:
            await interaction.response.send_message("You cannot decline/cancel this challenge.", ephemeral=True)
            return

        if status != "pending":
            await interaction.response.send_message("This challenge is no longer pending.", ephemeral=True)
            return

        # Refund challenger
        await self.cog.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (wager, challenger_id, interaction.guild.id))
        await self.cog.bot.db.execute("UPDATE challenges SET status = 'cancelled' WHERE id = ?", (self.challenge_id,))
        await self.cog.bot.db.commit()

        # Disable buttons
        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)

        await interaction.response.send_message(f"❌ Challenge #{self.challenge_id} has been cancelled/declined. Challenger's wager refunded.")


class Challenge(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Create database table
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS challenges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER,
                challenger_id INTEGER,
                opponent_id INTEGER,
                game TEXT,
                wager INTEGER,
                status TEXT, -- 'pending', 'active', 'completed', 'cancelled', 'disputed'
                winner_id INTEGER,
                created_at TEXT,
                accepted_at TEXT,
                reported_by INTEGER,
                reported_winner INTEGER
            )
        ''')
        await self.bot.db.commit()

    @commands.hybrid_group(name="challenge", invoke_without_command=True, description="Wager and challenge users in 1v1 matchups.")
    async def challenge_group(self, ctx):
        await ctx.send("Use `/challenge create <opponent> <game> <wager>`, `/challenge report`, or moderator commands.", ephemeral=True)

    @challenge_group.command(name="create", description="Wager Topics and challenge a member to a 1v1 duel.")
    async def create_challenge(self, ctx, opponent: discord.Member, game: str, wager: int):
        if opponent.bot or opponent == ctx.author:
            await ctx.send(embed=KamEmbeds.error("Invalid Opponent", "You cannot challenge bots or yourself!"), ephemeral=True)
            return

        if wager <= 0:
            await ctx.send(embed=KamEmbeds.error("Invalid Wager", "Wager amount must be greater than 0."), ephemeral=True)
            return

        # Check challenger balance
        async with self.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (ctx.author.id, ctx.guild.id)) as cursor:
            chall_row = await cursor.fetchone()

        if not chall_row or chall_row[0] < wager:
            await ctx.send(embed=KamEmbeds.error("Not Enough Topics", "You don't have enough Topics in your wallet to cover this wager."), ephemeral=True)
            return

        # Check opponent balance briefly to avoid spamming players who cannot pay
        async with self.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (opponent.id, ctx.guild.id)) as cursor:
            opp_row = await cursor.fetchone()

        if not opp_row or opp_row[0] < wager:
            await ctx.send(embed=KamEmbeds.error("Opponent Broke", f"{opponent.display_name} doesn't have enough Topics to match your wager of {wager:,}."), ephemeral=True)
            return

        # Deduct wager from challenger and save challenge to database
        await self.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (wager, ctx.author.id, ctx.guild.id))
        created_at = datetime.datetime.now().isoformat()
        
        cursor = await self.bot.db.execute(
            "INSERT INTO challenges (guild_id, challenger_id, opponent_id, game, wager, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, ctx.author.id, opponent.id, game, wager, "pending", created_at)
        )
        challenge_id = cursor.lastrowid
        await self.bot.db.commit()

        embed = discord.Embed(
            title="⚔️ Wager Challenge Issued!",
            description=f"{ctx.author.mention} has challenged {opponent.mention} to a duel!\n\n"
                        f"🎮 **Game:** {game}\n"
                        f"🪙 **Wager Pool:** **{wager * 2:,} Topics** total ({wager:,} entry each)\n\n"
                        f"Choose to accept or decline the duel using the buttons below.",
            color=KamEmbeds.PURPLE
        )
        embed.set_footer(text=f"Challenge ID: #{challenge_id} | Expires in 5 minutes.")

        view = ChallengeResponseView(self, challenge_id)
        await ctx.send(content=f"🔔 {opponent.mention}, you've been challenged by {ctx.author.mention}!", embed=embed, view=view)

    @challenge_group.command(name="report", description="Report the winner of an active challenge.")
    async def report_challenge(self, ctx, challenge_id: int, winner: discord.Member):
        # Fetch challenge
        async with self.bot.db.execute(
            "SELECT challenger_id, opponent_id, wager, status, reported_by, reported_winner FROM challenges WHERE id = ?",
            (challenge_id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await ctx.send(embed=KamEmbeds.error("Not Found", f"Challenge #{challenge_id} could not be found."), ephemeral=True)
            return

        challenger_id, opponent_id, wager, status, prev_reporter, prev_winner = row

        if ctx.author.id != challenger_id and ctx.author.id != opponent_id:
            await ctx.send(embed=KamEmbeds.error("Denied", "You are not part of this challenge!"), ephemeral=True)
            return

        if status != "active" and status != "disputed":
            await ctx.send(embed=KamEmbeds.error("Invalid Status", f"This challenge is not currently active (Status: {status})."), ephemeral=True)
            return

        if winner.id != challenger_id and winner.id != opponent_id:
            await ctx.send(embed=KamEmbeds.error("Invalid Winner", "The winner must be either the challenger or the opponent!"), ephemeral=True)
            return

        # Calculate pot
        total_pot = wager * 2

        if prev_reporter is None:
            # First report
            await self.bot.db.execute(
                "UPDATE challenges SET reported_by = ?, reported_winner = ? WHERE id = ?",
                (ctx.author.id, winner.id, challenge_id)
            )
            await self.bot.db.commit()
            
            other_player_id = opponent_id if ctx.author.id == challenger_id else challenger_id
            other_player = ctx.guild.get_member(other_player_id)
            other_mention = other_player.mention if other_player else "Your opponent"
            
            await ctx.send(embed=KamEmbeds.info(
                "Result Submitted",
                f"You reported {winner.mention} as the winner of Challenge #{challenge_id}.\n"
                f"{other_mention} must now run `/challenge report` matching this outcome to release the pot!"
            ))
        else:
            # Second report
            if prev_reporter == ctx.author.id:
                await ctx.send(embed=KamEmbeds.error("Already Reported", "You have already submitted your outcome. Waiting for your opponent."), ephemeral=True)
                return

            if prev_winner == winner.id:
                # Agreement! Release payouts
                await self.bot.db.execute(
                    "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
                    (total_pot, winner.id, ctx.guild.id)
                )
                await self.bot.db.execute(
                    "UPDATE challenges SET status = 'completed', winner_id = ? WHERE id = ?",
                    (winner.id, challenge_id)
                )
                await self.bot.db.commit()
                
                await ctx.send(embed=KamEmbeds.success(
                    "Challenge Finalized!",
                    f"🏆 Both players agreed on the outcome! **{winner.mention}** won the match and claimed the total pool of **{total_pot:,} Topics**!"
                ))
            else:
                # Disagreement! Set status to disputed
                await self.bot.db.execute("UPDATE challenges SET status = 'disputed' WHERE id = ?", (challenge_id,))
                await self.bot.db.commit()
                
                await ctx.send(embed=KamEmbeds.error(
                    "⚠️ Challenge Disputed!",
                    f"Both players reported different winners for Challenge #{challenge_id}!\n"
                    f"Escrow is locked. A moderator must resolve this using `/challenge resolve`."
                ))

    @challenge_group.command(name="resolve", description="Admin/Mod command to resolve disputed wagers.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def resolve_challenge(self, ctx, challenge_id: int, winner: discord.Member):
        async with self.bot.db.execute(
            "SELECT challenger_id, opponent_id, wager, status FROM challenges WHERE id = ?",
            (challenge_id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await ctx.send(embed=KamEmbeds.error("Not Found", f"Challenge #{challenge_id} not found."), ephemeral=True)
            return

        challenger_id, opponent_id, wager, status = row

        if status != "disputed" and status != "active":
            await ctx.send(embed=KamEmbeds.error("Not disputable", "This challenge does not need resolution."), ephemeral=True)
            return

        if winner.id != challenger_id and winner.id != opponent_id:
            await ctx.send(embed=KamEmbeds.error("Invalid Winner", "The winner must be either the challenger or the opponent."), ephemeral=True)
            return

        total_pot = wager * 2

        # Payout winner
        await self.bot.db.execute(
            "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
            (total_pot, winner.id, ctx.guild.id)
        )
        await self.bot.db.execute(
            "UPDATE challenges SET status = 'completed', winner_id = ? WHERE id = ?",
            (winner.id, challenge_id)
        )
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Disputed Resolved by Mod ⚖️",
            f"Moderator {ctx.author.mention} resolved Challenge #{challenge_id} in favor of **{winner.mention}**!\n"
            f"Awarded the total wager pot of **{total_pot:,} Topics**."
        ))

    @challenge_group.command(name="cancel", description="Cancel an active challenge and refund both wagers (Mod only).")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def cancel_challenge(self, ctx, challenge_id: int):
        async with self.bot.db.execute(
            "SELECT challenger_id, opponent_id, wager, status FROM challenges WHERE id = ?",
            (challenge_id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await ctx.send(embed=KamEmbeds.error("Not Found", f"Challenge #{challenge_id} not found."), ephemeral=True)
            return

        challenger_id, opponent_id, wager, status = row

        if status not in ["active", "disputed"]:
            await ctx.send(embed=KamEmbeds.error("Invalid Status", f"Cannot cancel challenge with status: {status}."), ephemeral=True)
            return

        # Refund both players
        await self.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (wager, challenger_id, ctx.guild.id))
        await self.bot.db.execute("UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?", (wager, opponent_id, ctx.guild.id))
        await self.bot.db.execute("UPDATE challenges SET status = 'cancelled' WHERE id = ?", (challenge_id,))
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Challenge Cancelled ⚖️",
            f"Moderator {ctx.author.mention} cancelled Challenge #{challenge_id}.\nBoth players received a refund of their wager (**{wager:,} Topics** each)."
        ))

async def setup(bot):
    await bot.add_cog(Challenge(bot))
