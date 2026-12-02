import { createSSRApp } from 'vue'
import App from './App.vue'
import store from './store'
import '@/styles/common.scss';
import '@/styles/theme.scss';
import NavBar from '@/components/Navbar/index.vue'
import NetFail from '@/components/NetFail/index.vue'
// 搴曢儴瀵艰埅
import UniFooter from '@/components/Foot/index.vue';
// import Vue from 'vue'

export function createApp() {
const app = createSSRApp(App)
app.use(store)


app.component('nav-bar', NavBar);
app.component('NavBar', NavBar);
app.component('net-fail', NetFail);
app.component('uni-footer', UniFooter);//搴曢儴瀵艰埅
app.component('UniFooter', UniFooter);
return { app };
}
