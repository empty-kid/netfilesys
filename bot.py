import telebot
from telebot import types
from telebot import apihelper

apihelper.proxy = {
    'https': 'socks5h://ABgkMr:HKnUEr@45.91.209.143:12064'
}

from db_manager import add_user, remove_user, init_db, check_user
from monitor import (
    check_space_only, check_disks_only,
    check_fans_only, check_all_info,
)

# --- токен ---
with open("gmlnetdrives_token.txt", "r", encoding="utf-8") as file:
    TG_TOKEN = file.readline().strip()
bot = telebot.TeleBot(TG_TOKEN)

init_db()

# --- Клавиатуры ---
def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(
        types.KeyboardButton("Подписаться на экстренные алерты"),
        types.KeyboardButton("Отписаться от экстренных алертов"),
        types.KeyboardButton("Проверить состояние хранилища файлов"),
    )
    return markup

def check_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(
        types.KeyboardButton("Проверить свободное место"),
        types.KeyboardButton("Проверить состояние дисков"),
        types.KeyboardButton("Проверить состояние вентиляторов"),
        types.KeyboardButton("Проверить всё"),
        types.KeyboardButton("Вернуться назад"),
    )
    return markup

def subscribed_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(
        types.KeyboardButton("Отписаться от экстренных алертов"),
        types.KeyboardButton("Проверить состояние хранилища файлов"),
    )
    return markup

def unsubscribed_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(
        types.KeyboardButton("Подписаться на экстренные алерты"),
        types.KeyboardButton("Проверить состояние хранилища файлов"),
    )
    return markup

# --- /start ---
@bot.message_handler(commands=['start'])
def start(message):
    name = message.from_user.first_name
    bot.send_message(
        message.chat.id,
        f"Привет, {name}! Этот бот контролирует хранилище файлов лаборатории.",
        reply_markup=unsubscribed_menu()
    )

# --- Подписка ---
@bot.message_handler(func=lambda m: m.text == "Подписаться на экстренные алерты")
def subscribe(message):
    chat_id = message.chat.id
    name = message.from_user.first_name
    res = add_user(chat_id, name)
    if res == "Добавлен":
        bot.send_message(chat_id, "Вы добавлены в рассылку экстренных алертов", reply_markup=subscribed_menu())
    elif res == "Уже был":
        bot.send_message(chat_id, "Вы уже были добавлены в рассылку", reply_markup=subscribed_menu())
    else:
        bot.send_message(chat_id, "Возникла ошибка, попробуйте ещё раз", reply_markup=unsubscribed_menu())

# --- Отписка ---
@bot.message_handler(func=lambda m: m.text == "Отписаться от экстренных алертов")
def unsubscribe(message):
    chat_id = message.chat.id
    res = remove_user(chat_id)
    if res == "Удален":
        bot.send_message(chat_id, "Вы отписались от экстренных алертов", reply_markup=unsubscribed_menu())
    elif res == "Не найден в базе":
        bot.send_message(chat_id, "Вы не были подписаны на экстренные алерты", reply_markup=unsubscribed_menu())
    else:
        bot.send_message(chat_id, "Возникла ошибка, попробуйте ещё раз", reply_markup=subscribed_menu())

# --- Меню проверки ---
@bot.message_handler(func=lambda m: m.text == "Проверить состояние хранилища файлов")
def open_check_menu(message):
    bot.send_message(message.chat.id, "Выберите, что хотите проверить", reply_markup=check_menu())

@bot.message_handler(func=lambda m: m.text == "Вернуться назад")
def back_to_main(message):
    if check_user(message.chat.id):
        bot.send_message(message.chat.id, "Главное меню", reply_markup=subscribed_menu())
    else:
        bot.send_message(message.chat.id, "Главное меню", reply_markup=unsubscribed_menu())

# --- Обработчики проверок ---
@bot.message_handler(func=lambda m: m.text == "Проверить свободное место")
def check_space(message):
    bot.send_message(message.chat.id, "Проверяю свободное место...")
    check_space_only(message.chat.id)
    bot.send_message(message.chat.id, "Готово.", reply_markup=check_menu())

@bot.message_handler(func=lambda m: m.text == "Проверить состояние дисков")
def check_disks(message):
    bot.send_message(message.chat.id, "Проверяю диски...")
    check_disks_only(message.chat.id)
    bot.send_message(message.chat.id, "Готово.", reply_markup=check_menu())

@bot.message_handler(func=lambda m: m.text == "Проверить состояние вентиляторов")
def check_fans(message):
    bot.send_message(message.chat.id, "Проверяю вентиляторы...")
    check_fans_only(message.chat.id)
    bot.send_message(message.chat.id, "Функция ещё не подключена", reply_markup=check_menu())

@bot.message_handler(func=lambda m: m.text == "Проверить всё")
def check_all(message):
    bot.send_message(message.chat.id, "Проверяю всё...")
    check_all_info(message.chat.id)
    bot.send_message(message.chat.id, "Готово.", reply_markup=check_menu())

print("Бот запущен...")
bot.infinity_polling()