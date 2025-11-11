#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Скрипт для парсинга отзывов 2GIS из CSV файла с результатами parser-2gis
"""

import csv
import json
import time
import requests
from typing import Optional, List, Dict
import argparse
from pathlib import Path
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class GISReviewsParser:
    """Парсер отзывов 2GIS"""
    
    def __init__(self, api_key: str = "6e7e1929-4ea9-4a5d-8c05-d601860389bd"):
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        
        # Настройка retry стратегии
        retry_strategy = Retry(
            total=5,  # Максимум 5 попыток
            backoff_factor=2,  # Экспоненциальная задержка: 2, 4, 8, 16, 32 секунды
            status_forcelist=[429, 500, 502, 503, 504],  # Коды ошибок для повтора
            allowed_methods=["GET"]  # Повторять только GET запросы
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
    
    def get_reviews(self, branch_id: str, limit: int = 50, max_reviews: int = 500) -> List[Dict]:
        """
        Получить отзывы для branch_id
        
        Args:
            branch_id: ID филиала
            limit: Количество отзывов за один запрос
            max_reviews: Максимальное количество отзывов для сбора
            
        Returns:
            Список отзывов
        """
        url = f"https://public-api.reviews.2gis.com/3.0/branches/{branch_id}/reviews"
        params = {
            'limit': limit,
            'is_advertiser': 'false',
            'fields': 'meta.providers,meta.branch_rating,meta.branch_reviews_count,meta.total_count,reviews.hiding_reason,reviews.emojis',
            'without_my_first_review': 'false',
            'rated': 'true',  # true = проверенные отзывы (все опубликованные)
            'sort_by': 'date_edited',  # сортировка по дате редактирования
            'key': self.api_key,
            'locale': 'ru_RU'
        }
        
        all_reviews = []
        page_count = 0
        max_pages = (max_reviews // limit) + 1
        
        try:
            while len(all_reviews) < max_reviews and page_count < max_pages:
                page_count += 1
                
                try:
                    # Увеличенный timeout: 30 секунд
                    response = self.session.get(url, params=params, timeout=30)
                    response.raise_for_status()
                    data = response.json()
                    
                    reviews = data.get('reviews', [])
                    if not reviews:
                        break
                    
                    all_reviews.extend(reviews)
                    
                    print(f"  ➜ Собрано отзывов: {len(all_reviews)}")
                    
                    # Проверяем наличие next_link для пагинации
                    next_link = data.get('meta', {}).get('next_link')
                    if not next_link or len(reviews) < limit:
                        break
                    
                    # Используем next_link напрямую для следующего запроса
                    url = next_link
                    params = {}  # Очищаем params, т.к. next_link уже содержит все параметры
                    
                    # Небольшая задержка между запросами
                    time.sleep(0.5)
                    
                except requests.exceptions.Timeout:
                    print(f"  ⚠️  Таймаут на странице {page_count}, повторная попытка через 5 сек...")
                    time.sleep(5)
                    continue  # Повторить попытку для этой страницы
                    
                except requests.exceptions.HTTPError as e:
                    if e.response.status_code in [502, 503, 504]:
                        print(f"  ⚠️  Ошибка сервера {e.response.status_code} на странице {page_count}, повтор через 10 сек...")
                        time.sleep(10)
                        continue  # Повторить попытку
                    else:
                        print(f"  ⚠️  HTTP ошибка {e.response.status_code}, сохраняем собранные отзывы")
                        break  # Прерываем, но возвращаем то, что собрали
                        
                except Exception as e:
                    print(f"  ⚠️  Неожиданная ошибка на странице {page_count}: {e}")
                    print(f"  💾 Сохраняем {len(all_reviews)} отзывов, собранных до ошибки")
                    break  # Прерываем, но возвращаем то, что собрали
            
            return all_reviews[:max_reviews]
            
        except Exception as e:
            print(f"  ❌ Критическая ошибка для {branch_id}: {e}")
            print(f"  💾 Возвращаем {len(all_reviews)} частично собранных отзывов")
            return all_reviews  # Возвращаем хотя бы то, что успели собрать
    
    def parse_csv_and_collect_reviews(self, input_csv: str, output_csv: str, max_reviews_per_firm: int = 500):
        """
        Парсить CSV и собрать отзывы для всех компаний
        
        Args:
            input_csv: Путь к входному CSV с результатами parser-2gis
            output_csv: Путь к выходному CSV с отзывами
            max_reviews_per_firm: Максимум отзывов на одну компанию
        """
        print(f"📖 Читаю CSV файл: {input_csv}")
        
        try:
            with open(input_csv, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                firms = list(reader)
        except FileNotFoundError:
            print(f"❌ Файл {input_csv} не найден!")
            return
        except Exception as e:
            print(f"❌ Ошибка чтения файла: {e}")
            return
        
        print(f"✅ Найдено компаний: {len(firms)}")
        print(f"🚀 Начинаю сбор отзывов...\n")
        
        # Подготовка выходного CSV
        fieldnames = [
            # Основная информация о компании из исходного CSV
            'Наименование',
            'Описание',
            'Рубрики',
            'Адрес',
            'Комментарий_к_адресу',
            'Почтовый_индекс',
            'Микрорайон',
            'Район',
            'Город',
            'Округ',
            'Регион',
            'Страна',
            'Часы_работы',
            'Часовой_пояс',
            'Рейтинг_компании',
            'Количество_отзывов_всего',
            'Телефон_1',
            'Телефон_2',
            'Телефон_3',
            'Веб_сайт_1',
            'Веб_сайт_2',
            'Instagram',
            'Twitter',
            'Facebook',
            'ВКонтакте',
            'WhatsApp_1',
            'WhatsApp_2',
            'WhatsApp_3',
            'Telegram',
            'YouTube',
            'Широта',
            'Долгота',
            '2GIS_URL',
            'Тип',
            # Информация об отзыве
            'Firm_ID',
            'Branch_ID',
            'Отзыв_ID',
            'Автор_отзыва',
            'Рейтинг_отзыва',
            'Текст_отзыва',
            'Дата_создания',
            'Дата_редактирования',
            'Количество_лайков',
            'Провайдер',
            'Фото_автора',
            'Количество_отзывов_автора'
        ]
        
        all_reviews_data = []
        successful_firms = 0
        failed_firms = 0
        total_reviews_collected = 0
        
        # Имя файла для промежуточного сохранения
        temp_output = output_csv.replace('.csv', '_temp.csv')
        
        for idx, firm in enumerate(firms, 1):
            # Извлекаем ВСЕ поля из исходного CSV
            firm_name = firm.get('Наименование', 'Неизвестно')
            firm_description = firm.get('Описание', '')
            firm_rubrics = firm.get('Рубрики', '')
            firm_address = firm.get('Адрес', '')
            firm_address_comment = firm.get('Комментарий к адресу', '')
            firm_postcode = firm.get('Почтовый индекс', '')
            firm_microdistrict = firm.get('Микрорайон', '')
            firm_district = firm.get('Район', '')
            firm_city = firm.get('Город', '')
            firm_okrug = firm.get('Округ', '')
            firm_region = firm.get('Регион', '')
            firm_country = firm.get('Страна', '')
            firm_schedule = firm.get('Часы работы', '')
            firm_timezone = firm.get('Часовой пояс', '')
            firm_rating = firm.get('Рейтинг', '')
            firm_review_count = firm.get('Количество отзывов', '')
            firm_phone1 = firm.get('Телефон 1', '')
            firm_phone2 = firm.get('Телефон 2', '')
            firm_phone3 = firm.get('Телефон 3', '')
            firm_website1 = firm.get('Веб-сайт 1', '')
            firm_website2 = firm.get('Веб-сайт 2', '')
            firm_instagram = firm.get('Instagram', '')
            firm_twitter = firm.get('Twitter', '')
            firm_facebook = firm.get('Facebook', '')
            firm_vk = firm.get('ВКонтакте', '')
            firm_whatsapp1 = firm.get('WhatsApp 1', '')
            firm_whatsapp2 = firm.get('WhatsApp 2', '')
            firm_whatsapp3 = firm.get('WhatsApp 3', '')
            firm_telegram = firm.get('Telegram', '')
            firm_youtube = firm.get('YouTube', '')
            firm_lat = firm.get('Широта', '')
            firm_lon = firm.get('Долгота', '')
            firm_url = firm.get('2GIS URL', '')
            firm_type = firm.get('Тип', '')
            
            if not firm_url:
                print(f"⚠️  [{idx}/{len(firms)}] {firm_name}: нет URL, пропускаю")
                failed_firms += 1
                continue
            
            # Извлекаем branch_id из URL
            # Формат URL: https://2gis.com/firm/70000001041081959
            try:
                branch_id = firm_url.split('/firm/')[-1].strip()
            except:
                print(f"⚠️  [{idx}/{len(firms)}] {firm_name}: не удалось извлечь branch_id")
                failed_firms += 1
                continue
            
            print(f"🔍 [{idx}/{len(firms)}] {firm_name} (Branch ID: {branch_id})")
            
            # Получаем отзывы через API с повторными попытками
            reviews = self.get_reviews(branch_id, max_reviews=max_reviews_per_firm)
            
            if reviews:
                print(f"  ✅ Получено отзывов: {len(reviews)}")
                successful_firms += 1
                total_reviews_collected += len(reviews)
                
                for review in reviews:
                    review_data = {
                        # Данные компании из исходного CSV
                        'Наименование': firm_name,
                        'Описание': firm_description,
                        'Рубрики': firm_rubrics,
                        'Адрес': firm_address,
                        'Комментарий_к_адресу': firm_address_comment,
                        'Почтовый_индекс': firm_postcode,
                        'Микрорайон': firm_microdistrict,
                        'Район': firm_district,
                        'Город': firm_city,
                        'Округ': firm_okrug,
                        'Регион': firm_region,
                        'Страна': firm_country,
                        'Часы_работы': firm_schedule,
                        'Часовой_пояс': firm_timezone,
                        'Рейтинг_компании': firm_rating,
                        'Количество_отзывов_всего': firm_review_count,
                        'Телефон_1': firm_phone1,
                        'Телефон_2': firm_phone2,
                        'Телефон_3': firm_phone3,
                        'Веб_сайт_1': firm_website1,
                        'Веб_сайт_2': firm_website2,
                        'Instagram': firm_instagram,
                        'Twitter': firm_twitter,
                        'Facebook': firm_facebook,
                        'ВКонтакте': firm_vk,
                        'WhatsApp_1': firm_whatsapp1,
                        'WhatsApp_2': firm_whatsapp2,
                        'WhatsApp_3': firm_whatsapp3,
                        'Telegram': firm_telegram,
                        'YouTube': firm_youtube,
                        'Широта': firm_lat,
                        'Долгота': firm_lon,
                        '2GIS_URL': firm_url,
                        'Тип': firm_type,
                        # Данные отзыва
                        'Firm_ID': branch_id,
                        'Branch_ID': branch_id,
                        'Отзыв_ID': review.get('id', ''),
                        'Автор_отзыва': review.get('user', {}).get('name', ''),
                        'Рейтинг_отзыва': review.get('rating', ''),
                        'Текст_отзыва': review.get('text', ''),
                        'Дата_создания': review.get('date_created', ''),
                        'Дата_редактирования': review.get('date_edited', ''),
                        'Количество_лайков': review.get('likes_count', 0),
                        'Провайдер': review.get('provider', ''),
                        'Фото_автора': review.get('user', {}).get('photo_preview_urls', {}).get('url', ''),
                        'Количество_отзывов_автора': review.get('user', {}).get('reviews_count', 0)
                    }
                    all_reviews_data.append(review_data)
                
                # Промежуточное сохранение после каждой компании
                try:
                    with open(temp_output, 'w', encoding='utf-8', newline='') as f:
                        writer = csv.DictWriter(f, fieldnames=fieldnames)
                        writer.writeheader()
                        writer.writerows(all_reviews_data)
                    print(f"  💾 Промежуточное сохранение: {total_reviews_collected} отзывов")
                except Exception as e:
                    print(f"  ⚠️  Ошибка промежуточного сохранения: {e}")
            else:
                print(f"  ⚠️  Отзывы не найдены")
                failed_firms += 1
            
            # Задержка между компаниями
            time.sleep(1)
            print()
        
        # Итоговая статистика
        print("\n" + "="*70)
        print("📊 СТАТИСТИКА СБОРА:")
        print("="*70)
        print(f"✅ Успешно обработано компаний: {successful_firms}/{len(firms)}")
        print(f"❌ Пропущено/Ошибки: {failed_firms}/{len(firms)}")
        print(f"📝 Всего собрано отзывов: {total_reviews_collected}")
        print(f"📊 Среднее отзывов на компанию: {total_reviews_collected/max(successful_firms, 1):.1f}")
        print("="*70 + "\n")
        
        # Сохранение финальных результатов
        if all_reviews_data:
            print(f"💾 Сохраняю финальные результаты в {output_csv}")
            try:
                with open(output_csv, 'w', encoding='utf-8', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(all_reviews_data)
                
                print(f"✅ Успешно сохранено {len(all_reviews_data)} отзывов!")
                
                # Удаляем временный файл
                try:
                    import os
                    if os.path.exists(temp_output):
                        os.remove(temp_output)
                        print(f"🗑️  Временный файл удалён")
                except:
                    pass
                    
            except Exception as e:
                print(f"❌ Ошибка сохранения файла: {e}")
                print(f"💡 Проверьте временный файл: {temp_output}")
        else:
            print("⚠️  Отзывы не были собраны")


def main():
    parser = argparse.ArgumentParser(
        description='Парсер отзывов 2GIS из CSV файла с результатами parser-2gis'
    )
    parser.add_argument(
        '-i', '--input',
        required=True,
        help='Путь к входному CSV файлу (результат parser-2gis)'
    )
    parser.add_argument(
        '-o', '--output',
        default='отзывы_2gis.csv',
        help='Путь к выходному CSV файлу с отзывами (по умолчанию: отзывы_2gis.csv)'
    )
    parser.add_argument(
        '-m', '--max-reviews',
        type=int,
        default=500,
        help='Максимальное количество отзывов на компанию (по умолчанию: 500)'
    )
    parser.add_argument(
        '-k', '--api-key',
        default='6e7e1929-4ea9-4a5d-8c05-d601860389bd',
        help='API ключ 2GIS'
    )
    
    args = parser.parse_args()
    
    print("=" * 70)
    print("🔥 Парсер отзывов 2GIS")
    print("=" * 70)
    print()
    
    reviews_parser = GISReviewsParser(api_key=args.api_key)
    reviews_parser.parse_csv_and_collect_reviews(
        input_csv=args.input,
        output_csv=args.output,
        max_reviews_per_firm=args.max_reviews
    )
    
    print("\n" + "=" * 70)
    print("✨ Готово!")
    print("=" * 70)


if __name__ == '__main__':
    main()