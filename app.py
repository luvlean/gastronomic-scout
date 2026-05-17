from flask import Flask, render_template, request, jsonify
from database import Database

app = Flask(__name__)
db = Database()

MOOD_CATEGORIES = {
    'романтика': ['романтичная','ужин','вино','свечи','тихая','панорама','атмосферная'],
    'быстро':    ['быстрая','обед','бургеры','перекус','шаурма','хот доги','фастфуд'],
    'тусовка':   ['дружеская','вечеринки','пиво','молодежь','бар','компания','модная'],
    'семья':     ['семейная','дети','традиции','уютно','обед','русская','столовая'],
    'работа':    ['работа','встречи','кофе','wi-fi','тихая','деловая','кофейня','завтраки'],
    'экзотика':  ['восток','азия','необычно','узбекская','турецкая','японская','суши'],
    'премиум':   ['высокий','вип','дорого','гастрономия','сеты','панорама'],
    'уют':       ['уютная','кофе','десерты','сладкое','тихий','расслабиться'],
    'мясо':      ['гриль','мясо','стейки','шашлык','барбекю','печь'],
    'улица':     ['уличная','шаурма','дёнер','ночной','недорого','перекус'],
    'вечеринка': ['бар','пиво','коктейли','музыка','поздно','тусовка'],
    'дешево':    ['бюджетный','недорого','студенты','экономно','столовая'],
    'история':   ['историческая','русская','традиции','советская','ГУМ','арбат'],
}


@app.route('/')
def index():
    return render_template('index.html', mood_categories=MOOD_CATEGORIES)


@app.route('/search', methods=['POST'])
def search_restaurants():
    try:
        data = request.get_json()
        mood = (data.get('mood') or '').strip().lower()
        if not mood:
            return jsonify({'error': 'Введите описание настроения'}), 400
        results = db.search_restaurants(mood)
        return jsonify({'success': True, 'results': results, 'count': len(results)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/restaurants')
def get_all():
    try:
        results = db.get_all_restaurants()
        return jsonify({'success': True, 'results': results, 'count': len(results)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/restaurants/<int:rid>')
def get_one(rid):
    try:
        r = db.get_restaurant_by_id(rid)
        if not r:
            return jsonify({'error': 'Не найдено'}), 404
        return jsonify({'success': True, 'result': r})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/mood-suggestions')
def mood_suggestions():
    return jsonify({'suggestions': list(MOOD_CATEGORIES.keys())})


@app.route('/status')
def status():
    return jsonify({'total': db.count(), 'osm': db.osm_count()})


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
