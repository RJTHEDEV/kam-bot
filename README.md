# 🎮 KAM BOT

KAM BOT is an all-in-one Discord community engagement, gaming highlights, and economy bot tailored for the streamer **kamdatopic** and the **KAMFAM** community.

## 🚀 Features

*   **🎮 Custom Gaming Economy:** Earn "Topics" via daily quests (`/quest`), mini-games, slot machines, blackjack, and predictions.
*   **🎬 Stream Clips System:** Members can submit their favorite stream clips (`/clip submit`). Moderators can approve or reject submissions from a review channel, rewarding the submitter with Topics.
*   **🎫 Ticket Support System:** Setup custom support and application portals (`/ticket_setup`) that open dedicated channels with claim buttons for staff.
*   **📅 Streaming Schedule:** Admins can post streaming schedules, and users can subscribe to receive DM notifications before a live stream starts.
*   **🔔 Content Alerts:** Automatically announce new content from Twitch, Kick, YouTube, and TikTok.
*   **🛡️ Automod & Moderation:** Full suite of moderation commands and automated filters (spam, caps, banned words) with action logging.
*   **🎭 Custom Character Sheets:** Allow members to register and showcase gaming/RP character cards.

## 🛠️ Installation & Setup

1.  **Clone the Repository:**
    ```bash
    git clone https://github.com/RJTHEDEV/kam-bot.git
    cd kam-bot
    ```

2.  **Install Dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

3.  **Setup Environment Variables:**
    Create a `.env` file in the root directory:
    ```ini
    KAM_BOT_TOKEN=your_discord_bot_token
    TWITCH_CLIENT_ID=your_twitch_client_id
    TWITCH_CLIENT_SECRET=your_twitch_client_secret
    YOUTUBE_API_KEY=your_youtube_api_key
    ```

4.  **Run the Bot:**
    ```bash
    python bot.py
    ```

## 📜 License

This project is licensed under the MIT License.
