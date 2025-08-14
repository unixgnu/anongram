#!/usr/bin/env python3
"""
Скрипт запуска оптимизированной версии бота
"""

import os
import sys
import asyncio
import subprocess
from pathlib import Path

def check_dependencies():
    """Проверка зависимостей"""
    print("🔍 Проверка зависимостей...")
    
    required_packages = [
        'aiogram', 'aiosqlite', 'dotenv', 'redis', 'aiofiles', 'psutil'
    ]
    
    missing_packages = []
    
    for package in required_packages:
        try:
            __import__(package)
            print(f"✅ {package}")
        except ImportError:
            missing_packages.append(package)
            print(f"❌ {package}")
    
    if missing_packages:
        print(f"\n⚠️ Отсутствуют пакеты: {', '.join(missing_packages)}")
        print("📦 Установите их командой:")
        print("   pip install -r requirements_optimized.txt")
        return False
    
    print("✅ Все зависимости установлены")
    return True

def check_config():
    """Проверка конфигурации"""
    print("\n🔧 Проверка конфигурации...")
    
    # Проверяем .env файл
    if not os.path.exists('.env'):
        print("❌ Файл .env не найден")
        print("📝 Создайте файл .env на основе env_example.txt")
        return False
    
    # Проверяем токен бота
    from dotenv import load_dotenv
    load_dotenv()
    
    bot_token = os.getenv('BOT_TOKEN')
    if not bot_token:
        print("❌ BOT_TOKEN не найден в .env файле")
        return False
    
    admin_id = os.getenv('ADMIN_ID')
    if not admin_id:
        print("⚠️ ADMIN_ID не найден в .env файле")
    
    print("✅ Конфигурация корректна")
    return True

def check_database():
    """Проверка базы данных"""
    print("\n🗄️ Проверка базы данных...")
    
    # Проверяем наличие старой JSON базы
    if os.path.exists('bot_data.json'):
        print("📋 Найдена старая JSON база данных")
        
        if not os.path.exists('bot_data.db'):
            print("🔄 Требуется миграция данных")
            response = input("Выполнить миграцию? (y/n): ").lower()
            
            if response == 'y':
                print("🚀 Запуск миграции...")
                try:
                    env = dict(os.environ)
                    env.setdefault('PYTHONIOENCODING', 'utf-8')
                    env.setdefault('PYTHONUTF8', '1')
                    result = subprocess.run(
                        [sys.executable, 'migrate_data.py'],
                        capture_output=True,
                        text=True,
                        encoding='utf-8',
                        env=env
                    )
                    if result.returncode == 0:
                        print("✅ Миграция завершена успешно")
                    else:
                        print(f"❌ Ошибка миграции: {result.stderr}")
                        return False
                except Exception as e:
                    print(f"❌ Ошибка запуска миграции: {e}")
                    return False
            else:
                print("⚠️ Миграция пропущена. Бот будет работать с пустой базой.")
        else:
            print("✅ SQLite база данных уже существует")
    else:
        print("✅ Старая база данных не найдена")
    
    return True

def run_performance_test():
    """Запуск теста производительности"""
    print("\n🧪 Запуск теста производительности...")
    
    response = input("Выполнить тест производительности? (y/n): ").lower()
    
    if response == 'y':
        try:
            print("🚀 Запуск тестов...")
            env = dict(os.environ)
            env.setdefault('PYTHONIOENCODING', 'utf-8')
            env.setdefault('PYTHONUTF8', '1')
            result = subprocess.run(
                [sys.executable, 'performance_test.py'],
                capture_output=True,
                text=True,
                encoding='utf-8',
                env=env
            )
            
            if result.returncode == 0:
                print("✅ Тесты завершены успешно")
                print("\n📊 Результаты:")
                print(result.stdout)
            else:
                print(f"❌ Ошибка тестов: {result.stderr}")
        except Exception as e:
            print(f"❌ Ошибка запуска тестов: {e}")
    else:
        print("⚠️ Тесты пропущены")

def start_bot():
    """Запуск бота"""
    print("\n🚀 Запуск оптимизированного бота...")
    
    try:
        # Импортируем и запускаем бота
        from main_optimized import main
        
        print("✅ Бот запущен успешно!")
        print("💡 Для остановки нажмите Ctrl+C")
        print("📊 Логи сохраняются в bot.log")
        
        # Запускаем бота
        asyncio.run(main())
        
    except KeyboardInterrupt:
        print("\n🛑 Бот остановлен пользователем")
    except Exception as e:
        print(f"❌ Ошибка запуска бота: {e}")
        print("🔧 Проверьте логи для деталей")

def main():
    """Основная функция"""
    print("🤖 Оптимизированный Telegram бот")
    print("=" * 50)
    
    # Проверки
    if not check_dependencies():
        return
    
    if not check_config():
        return
    
    if not check_database():
        return
    
    # Опциональный тест производительности
    run_performance_test()
    
    # Запуск бота
    start_bot()

if __name__ == "__main__":
    main()
