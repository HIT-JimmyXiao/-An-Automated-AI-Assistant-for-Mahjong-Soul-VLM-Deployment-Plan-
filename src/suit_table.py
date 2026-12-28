"""Build the GPU's base-5 suit distance tables. Regenerate with python suit_table.py."""
from itertools import combinations_with_replacement
import numpy as np
from paths import MODEL

TABLE = MODEL / 'suit_distance.npz'
FINISH = TABLE.with_name('suit_finish.npz')


def finish_masks(ranks):
    """Bits 0..8: completing draws, 9: complete, 10: pair, 11: pair after draw."""
    powers = [5**i for i in range(ranks)]
    sets = [(i,)*3 for i in range(ranks)]
    if ranks == 9:
        sets += [(i,i+1,i+2) for i in range(7)]
    mask = np.zeros(5**ranks, np.uint16)
    for n in range(5):
        for groups in combinations_with_replacement(sets, n):
            items = sum(groups, ())
            if any(items.count(i)>4 for i in items):continue
            base = sum(powers[i] for i in items)
            for pair in range(-1,ranks):
                if pair>=0 and items.count(pair)>2:continue
                k = base if pair<0 else base+2*powers[pair]
                mask[k] |= 512 | (1024 if pair>=0 else 0)
                for i in set(items) | ({pair} if pair>=0 else set()):
                    mask[k-powers[i]] |= (1<<i) | (2048 if pair>=0 else 0)
    return mask


def build_finish():
    FINISH.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(FINISH, normal=finish_masks(9), honors=finish_masks(7))


def distances(ranks):
    # 10 nibbles per address, indexed by number of melds + 5 * has_pair.
    powers = [5**i for i in range(ranks)]
    sets = [(i,)*3 for i in range(ranks)]
    if ranks == 9:
        sets += [(i,i+1,i+2) for i in range(7)]
    result = np.zeros(5**ranks, np.uint64)
    for entry in range(10):
        costs = np.full(result.size, 15, np.uint8)
        for groups in combinations_with_replacement(sets, entry % 5):
            target = sum(groups, ())
            for k in (range(ranks) if entry >= 5 else (None,)):
                tiles = target if k is None else target + (k,k)
                if all(tiles.count(i) <= 4 for i in set(tiles)):
                    costs[sum(powers[i] for i in tiles)] = 0
        # min_target sum_i max(target[i] - hand[i], 0)
        for stride in powers:
            m = costs.reshape(-1, 5, stride)
            for i in range(1,5):
                np.minimum(m[:,i], m[:,i-1], out=m[:,i])
            for i in range(3,-1,-1):
                np.minimum(m[:,i], m[:,i+1]+1, out=m[:,i])
        result |= costs.astype(np.uint64) << entry*4
    return result


if __name__ == '__main__':
    TABLE.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(TABLE, normal=distances(9), honors=distances(7))
    build_finish()
    print(TABLE, TABLE.stat().st_size)
